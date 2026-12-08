"""Main agent graph: guard, plan, execute in parallel, synthesize, verify.

  START -> guard -(out of scope)-> refuse -> END
              \\-(in scope)-> planner =Send=> run_subtask (x N, parallel) -> synthesizer -> verifier
                               ^                                                ^          |
                               |                                                |          |
                               +---- replan: evidence missing ------------------+----------+
                                                        repair: wording unsupported --------+
                                                                                accept -> END
"""

from __future__ import annotations

import json
import re
from datetime import date

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from aiact.config import get_settings
from aiact.graph import prompts
from aiact.graph.rag_subgraph import rag_graph
from aiact.graph.state import (
    AgentState,
    GuardDecision,
    Plan,
    SearchStep,
    Subtask,
    SubtaskState,
    Verdict,
)
from aiact.graph.tracing import traced
from aiact.llm import CITATION_RE, get_llm
from aiact.tools.deadlines import SCHEDULE, deadline_calculator
from aiact.tools.fines import fine_calculator

MAX_PASSAGES_PER_SEARCH = 4
MAX_LINKED_PER_SEARCH = 3  # linked amendments / base articles
EVIDENCE_CHARS = 1100
TOOL_LABELS = {"fine": "fine_calculator", "deadline": "deadline_calculator"}
OBLIGATION_MENU = "\n".join(f"  {k}: {v[2]}" for k, v in SCHEDULE.items())


# --------------------------------------------------------------------------- guard


@traced("guard")
async def guard(state: AgentState) -> dict:
    d = await get_llm().structured(
        prompts.GUARD, state["question"], GuardDecision, ctx={"question": state["question"]},
        fallback=GuardDecision(in_scope=True))
    today = state.get("today") or get_settings().today or date.today().isoformat()
    return {"in_scope": d.in_scope, "today": today, "round": 0, "_detail": d.model_dump()}


def after_guard(state: AgentState) -> str:
    return "planner" if state["in_scope"] else "refuse"


@traced("refuse")
async def refuse(state: AgentState) -> dict:
    return {"answer": prompts.REFUSAL, "citations": []}


# --------------------------------------------------------------------------- planner

_MONEY = re.compile(r"(?:€|eur\s*|euro\s*)?\s*(\d+(?:[.,]\d+)?)\s*(bn|billion|b|m|mn|million|k)?\b"
                    r"\s*(?:€|eur|euros?)?", re.I)
_SCALE = {"bn": 1e9, "billion": 1e9, "b": 1e9, "m": 1e6, "mn": 1e6, "million": 1e6, "k": 1e3}


def parse_turnover(text: str) -> float | None:
    """Fallback when the planner leaves annual_turnover_eur empty: '€2bn' -> 2e9."""
    for m in _MONEY.finditer(text):
        if m[2] and ("€" in m[0] or "eur" in m[0].lower() or "turnover" in text.lower()):
            return float(m[1].replace(",", ".")) * _SCALE[m[2].lower()]
    return None


def validate_plan(subtasks: list[Subtask], question: str, max_n: int) -> list[Subtask]:
    """Repair what a small model gets wrong: tool calls with missing arguments become
    searches; duplicates are dropped; an empty plan becomes one search."""
    out: list[Subtask] = []
    seen: set[str] = set()
    for st in subtasks:
        if st.kind == "fine":
            st.annual_turnover_eur = st.annual_turnover_eur or parse_turnover(question)
            st.company_size = st.company_size or "large"
            if not st.violation_type or not st.annual_turnover_eur:
                st = Subtask(kind="search", query=st.query or question)
        elif st.kind == "deadline" and st.obligation not in SCHEDULE:
            st = Subtask(kind="search", query=st.query or question)
        key = (st.query.lower().strip() if st.kind == "search" else
               json.dumps(st.model_dump(exclude={"query"}), sort_keys=True))
        if key and key not in seen:
            seen.add(key)
            out.append(st)
    return out[:max_n] or [Subtask(kind="search", query=question)]


@traced("planner")
async def planner(state: AgentState) -> dict:
    s = get_settings()
    system = prompts.PLANNER.format(obligations=OBLIGATION_MENU, today=state["today"])
    user = f"Question: {state['question']}"
    verdict = state.get("verdict") or {}
    replanning = verdict.get("action") == "replan"
    if replanning:
        done = [f"{r['kind']}: {r['query']}" for r in state.get("results", [])]
        user += "\n\n" + prompts.REPLAN.format(feedback=verdict.get("missing_evidence", ""),
                                               done="; ".join(done))
    plan = await get_llm().structured(
        system, user, Plan, ctx={"question": state["question"], "replan": replanning},
        fallback=Plan(subtasks=[SearchStep(kind="search", query=state["question"])]))
    subtasks = validate_plan(plan.to_subtasks(), state["question"], s.max_subtasks)
    if replanning:  # only new work: never re-run a subtask that already succeeded
        done_keys = {(r["kind"], r["query"].lower()) for r in state.get("results", [])}
        subtasks = [t for t in subtasks if (t.kind, t.query.lower()) not in done_keys] or subtasks
    return {"plan": [st.model_dump() for st in subtasks],
            "_detail": {"replan": replanning,
                        "subtasks": [st.model_dump(exclude_none=True) for st in subtasks]}}


def fan_out(state: AgentState) -> list[Send]:
    """Map step: one independent run_subtask per planned subtask, run in parallel.
    Results are merged by the `results` reducer and re-sorted by id before synthesis,
    so completion order never leaks into prompts."""
    base = len(state.get("results", []))
    return [Send("run_subtask", SubtaskState(question=state["question"], today=state["today"],
                                             round=state.get("round", 0), id=base + i,
                                             subtask=st))
            for i, st in enumerate(state["plan"])]


# --------------------------------------------------------------------------- execute


@traced("run_subtask")
async def run_subtask(state: SubtaskState, config: RunnableConfig) -> dict:
    st = Subtask(**state["subtask"])
    result = {"id": state["id"], "round": state["round"], "kind": st.kind, "query": st.query}
    trace: list = []
    try:
        if st.kind == "fine":
            result["tool"] = "fine_calculator"
            result["output"] = await fine_calculator.ainvoke({
                "violation_type": st.violation_type,
                "annual_turnover_eur": st.annual_turnover_eur,
                "company_size": st.company_size or "large"})
        elif st.kind == "deadline":
            result["tool"] = "deadline_calculator"
            result["output"] = await deadline_calculator.ainvoke({
                "obligation": st.obligation, "reference_date": state["today"]})
        else:
            result["tool"] = "search_ai_act"
            out = await rag_graph.ainvoke({"query": st.query}, config)
            result["output"] = {"passages": out.get("relevant", []), "query": out.get("query"),
                                "retries": out.get("retries", 0), "grading": out.get("grading")}
            trace = out.get("trace", [])
    except Exception as e:  # a failing tool must not kill the whole answer
        result["error"] = f"{type(e).__name__}: {e}"
    return {"results": [result], "trace": trace,
            "_detail": {"id": state["id"], "kind": st.kind, "tool": result.get("tool"),
                        "error": result.get("error")}}


# --------------------------------------------------------------------------- citations


def extract_citations(answer: str) -> list[str]:
    """'[A; B]' and '[A, B]' are two citations. A comma can also sit inside a label
    ('Art. 1(40) → Article 113'), so only split where the next part starts a new label."""
    out: list[str] = []
    for group in CITATION_RE.findall(answer):
        parts = re.split(r"\s*[;,]\s*(?=AI Act|Omnibus|fine_calculator|deadline_calculator)",
                         group)
        out += [p.strip() for p in parts if p.strip()]
    return list(dict.fromkeys(out))


def citation_valid(cited: str, labels: set[str]) -> bool:
    """Exact label, or a paragraph-level refinement of one ('AI Act Article 26(2)')."""
    return cited in labels or any(cited.startswith(lab + "(") for lab in labels)


# --------------------------------------------------------------------------- synthesize


def build_evidence(results: list[dict]) -> tuple[str, set[str]]:
    """Render subtask results as labelled evidence blocks; return text and valid labels."""
    blocks, labels, seen = [], set(), set()
    for r in sorted(results, key=lambda r: r["id"]):
        if r.get("error"):
            blocks.append(f"(subtask '{r['query']}' failed: {r['error']})")
            continue
        out = r.get("output", {})
        if r["kind"] in TOOL_LABELS:
            label = TOOL_LABELS[r["kind"]]
            labels.add(label)
            blocks.append(f"[{label}] {out.get('explanation', json.dumps(out))}")
            continue
        passages = out.get("passages", [])
        base = [p for p in passages if not p.get("linked")][:MAX_PASSAGES_PER_SEARCH]
        linked = [p for p in passages if p.get("linked")][:MAX_LINKED_PER_SEARCH]
        for p in base + linked:
            if p["id"] in seen:
                continue
            seen.add(p["id"])
            labels.add(p["citation"])
            title = f" ({p['title']})" if p.get("title") and p["doc_type"] != "amendment" else ""
            weak = " (low relevance)" if p.get("weak") else ""
            blocks.append(f"[{p['citation']}]{title}{weak}\n{p['text'][:EVIDENCE_CHARS]}")
    return "\n\n".join(blocks), labels


@traced("synthesizer")
async def synthesizer(state: AgentState) -> dict:
    evidence, labels = build_evidence(state.get("results", []))
    user = f"Question: {state['question']}\n\nEVIDENCE:\n{evidence}"
    verdict = state.get("verdict") or {}
    repairing = verdict.get("action") == "repair"
    if repairing:
        user += ("\n\nYour previous answer was:\n" + state.get("answer", "") +
                 "\n\nA fact checker found these claims unsupported by the evidence: " +
                 "; ".join(verdict.get("unsupported_claims", [])) +
                 "\nWrite the answer again, removing or correcting those claims. Do not "
                 "mention the fact checker.")
    answer = await get_llm().text(prompts.SYNTHESIZER.format(today=state["today"]), user,
                                  ctx={"question": state["question"], "evidence": evidence,
                                       "results": state.get("results", [])})
    cited = extract_citations(answer)
    return {"answer": answer, "citations": cited,
            "_detail": {"evidence_chars": len(evidence), "labels": sorted(labels),
                        "repair": repairing}}


# --------------------------------------------------------------------------- verify


def _norm(text: str) -> str:
    return re.sub(r"[\s\u00a0\u202f]+", " ", text.lower())


def mentions_amount(text: str, eur: float) -> bool:
    """'60,000,000', '60 000 000', '60 million', '€60m', '60.0 million' all count."""
    t = _norm(text).replace(" 000", ",000")
    m = eur / 1e6
    forms = {f"{eur:,.0f}", f"{m:g} million", f"{m:g}m", f"{m:g} m", f"{m:.1f} million"}
    if eur >= 1e9:
        forms |= {f"{eur / 1e9:g} billion", f"{eur / 1e9:g}bn"}
    return any(f in t for f in forms)


def mentions_date(text: str, iso: str) -> bool:
    d, t = date.fromisoformat(iso), _norm(text)
    forms = {iso, f"{d:%-d %B %Y}", f"{d:%-d %b %Y}", f"{d:%B %-d, %Y}", f"{d:%-d.%-m.%Y}"}
    return any(f.lower() in t for f in forms)


@traced("verifier")
async def verifier(state: AgentState) -> dict:
    """Two checks: deterministic (every citation must be an evidence label; tool numbers
    must appear unchanged) and an LLM claim-support check. It then chooses the action:
    accept, replan (evidence missing -> planner) or repair (wording -> synthesizer)."""
    s = get_settings()
    results = state.get("results", [])
    evidence, labels = build_evidence(results)
    answer, cited = state["answer"], state.get("citations", [])

    invalid = [c for c in cited if not citation_valid(c, labels)]
    problems: list[str] = []
    if invalid:
        problems.append(f"citations not in evidence: {', '.join(invalid)}")
    if not cited and labels:
        problems.append("answer has no citations")
    for r in results:  # tool figures must survive into the answer unchanged
        out = r.get("output") or {}
        if r["kind"] == "fine" and out and not mentions_amount(answer, out["max_fine_eur"]):
            problems.append(f"fine amount EUR {out['max_fine_eur']:,.0f} not stated")
        if r["kind"] == "deadline" and out and not mentions_date(answer, out["applies_from"]):
            problems.append(f"date {out['applies_from']} not stated")

    verdict = await get_llm().structured(  # on invalid output, rely on the code checks
        prompts.VERIFIER,
        f"QUESTION:\n{state['question']}\n\nEVIDENCE:\n{evidence}\n\nANSWER:\n{answer}", Verdict,
        ctx={"answer": answer, "evidence": evidence}, fallback=Verdict(grounded=True))
    v = verdict.model_dump()
    v["unsupported_claims"] = v["unsupported_claims"] + problems
    v["grounded"] = v["grounded"] and not problems

    rnd = state.get("round", 0)
    if v["grounded"]:
        v["action"] = "accept"
    elif rnd >= s.max_revisions:
        v["action"] = "give_up"
    elif v["missing_evidence"].strip():
        v["action"] = "replan"
    else:
        v["action"] = "repair"

    update: dict = {"verdict": v, "_detail": v}
    if v["action"] in ("replan", "repair"):
        update["round"] = rnd + 1
    elif v["action"] == "give_up":
        issues = "; ".join(v["unsupported_claims"]) or v["missing_evidence"] or "unspecified"
        update["answer"] = (answer + "\n\n> ⚠️ Not every statement above could be verified "
                            f"against the sources: {issues}")
    return update


def after_verify(state: AgentState) -> str:
    return {"replan": "planner", "repair": "synthesizer"}.get(
        state.get("verdict", {}).get("action"), END)


# --------------------------------------------------------------------------- build


def build_graph(checkpointer=None):
    g = StateGraph(AgentState)
    g.add_node("guard", guard)
    g.add_node("refuse", refuse)
    g.add_node("planner", planner)
    g.add_node("run_subtask", run_subtask)
    g.add_node("synthesizer", synthesizer)
    g.add_node("verifier", verifier)

    g.add_edge(START, "guard")
    g.add_conditional_edges("guard", after_guard, ["planner", "refuse"])
    g.add_edge("refuse", END)
    g.add_conditional_edges("planner", fan_out, ["run_subtask"])
    g.add_edge("run_subtask", "synthesizer")
    g.add_edge("synthesizer", "verifier")
    g.add_conditional_edges("verifier", after_verify, ["planner", "synthesizer", END])
    return g.compile(checkpointer=checkpointer, name="aiact_agent")


graph = build_graph()
