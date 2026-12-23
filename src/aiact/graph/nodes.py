"""The seven nodes of the main graph. Each reads the state, calls a model, a tool or the RAG
subgraph, and returns a state update. The rules they apply are in aiact.graph.planning and
aiact.graph.verification; the edges are in aiact.graph.main_graph.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date

from langchain_core.runnables import RunnableConfig
from langgraph.types import Overwrite

from aiact.config import get_settings
from aiact.evidence import build_evidence, extract_citations
from aiact.graph import prompts
from aiact.graph.completion import complete
from aiact.graph.planning import (
    add_question_search,
    names_act_terms,
    size_stated,
    subtask_key,
    validate_plan,
)
from aiact.graph.rag_subgraph import rag_graph
from aiact.graph.state import (
    AgentState,
    Draft,
    GuardDecision,
    Plan,
    SearchStep,
    Subtask,
    SubtaskState,
    Verdict,
)
from aiact.graph.tracing import traced
from aiact.graph.verification import (
    blank_if_none,
    check_answer,
    check_claims,
    decide_action,
    finalize_unverified,
    merge_verdict,
    split_uncovered,
    tool_outputs,
)
from aiact.grounding import render_claims
from aiact.llm import get_llm, had_truncated_call
from aiact.retrieval.store import get_store
from aiact.tools.deadlines import SCHEDULE, deadline_calculator
from aiact.tools.fines import eur, fine_calculator, fine_tiers

OBLIGATION_MENU = "\n".join(f"  {k}: {v[2]}" for k, v in SCHEDULE.items())


# --------------------------------------------------------------------------- guard


@traced("guard")
async def guard(state: AgentState) -> dict:
    d = await get_llm().structured(
        prompts.GUARD, state["question"], GuardDecision, ctx={"question": state["question"]},
        fallback=GuardDecision(in_scope=True))
    s = get_settings()
    today = state.get("today") or s.today or date.today().isoformat()
    in_scope = d.in_scope or (s.guard_act_terms and names_act_terms(state["question"]))
    return {"in_scope": in_scope, "today": today, "round": 0, "_detail": d.model_dump()}


@traced("refuse")
async def refuse(state: AgentState) -> dict:
    return {"answer": prompts.REFUSAL, "citations": []}


# --------------------------------------------------------------------------- plan


@traced("planner")
async def planner(state: AgentState) -> dict:
    s = get_settings()
    system = prompts.PLANNER.format(obligations=OBLIGATION_MENU, today=state["today"])
    user = f"Question: {state['question']}"
    verdict = state.get("verdict") or {}
    replanning = verdict.get("action") == "replan"
    succeeded = [r for r in state.get("results", []) if not r.get("error")]
    if replanning:
        done = [f"{r['kind']}: {r['query']}" for r in succeeded]
        user += "\n\n" + prompts.REPLAN.format(feedback=verdict.get("missing_evidence", ""),
                                               done="; ".join(done))
    plan = await get_llm().structured(
        system, user, Plan, ctx={"question": state["question"]},
        fallback=Plan(subtasks=[SearchStep(kind="search", query=state["question"])]))
    subtasks = validate_plan(plan.to_subtasks(), state["question"], s.max_subtasks)
    if s.question_search and not replanning:
        subtasks = add_question_search(subtasks, state["question"], s.max_subtasks)
    if replanning:  # only new work: never re-run a subtask that already succeeded
        done_keys = {r["key"] for r in succeeded if r.get("key")}
        subtasks = [t for t in subtasks if subtask_key(t) not in done_keys]
        if not subtasks:
            # Nothing new planned: search with the question. The verifier's complaint is
            # prose, not a query, and retrieved poorly (EVAL_JOURNAL, q14); it is added
            # only when the question itself was already searched.
            query = state["question"]
            if subtask_key(Subtask(kind="search", query=query)) in done_keys:
                query = f"{query} {verdict.get('missing_evidence') or ''}".strip()
            subtasks = [Subtask(kind="search", query=query[:300])]
    return {"plan": [st.model_dump() for st in subtasks],
            "_detail": {"replan": replanning,
                        "subtasks": [st.model_dump(exclude_none=True) for st in subtasks]}}


# --------------------------------------------------------------------------- execute


async def _calculate_fine(st: Subtask, question: str) -> dict:
    args = {"violation_type": st.violation_type,
            "annual_turnover_eur": st.annual_turnover_eur}
    output = await fine_calculator.ainvoke(
        {**args, "company_size": st.company_size or "large"})
    if not size_stated(question):
        assumption = "The question does not state the company size; this assumes a large undertaking."
        if st.violation_type == "gpai_provider":
            assumption += " Art. 101 has no SME/SMC reduction."
        else:
            sme = await fine_calculator.ainvoke({**args, "company_size": "sme"})
            assumption += (f" For an SME the lower amount applies: maximum "
                           f"{eur(sme['max_fine_eur'])} (Art. 99(6)).")
            smc = await fine_calculator.ainvoke({**args, "company_size": "smc"})
            assumption += (f" For an SMC the {smc['rule']} amount applies: maximum "
                           f"{eur(smc['max_fine_eur'])}; Art. 99(6a) relief covers only "
                           "paragraphs 4 and 5, not prohibited practices.")
        output["assumption"] = assumption
        output["explanation"] += " " + output["assumption"]
    return output


@traced("run_subtask")
async def run_subtask(state: SubtaskState, config: RunnableConfig) -> dict:
    st = Subtask(**state["subtask"])
    result = {"id": state["id"], "round": state["round"], "kind": st.kind, "query": st.query,
              "key": subtask_key(st), "args": st.model_dump(exclude_none=True)}
    trace: list = []
    try:
        if st.kind == "fine" and (st.violation_type is None or st.annual_turnover_eur is None):
            result["tool"] = "fine_calculator"
            result["output"] = fine_tiers()
        elif st.kind == "fine":
            result["tool"] = "fine_calculator"
            result["output"] = await _calculate_fine(st, state["question"])
        elif st.kind == "deadline":
            result["tool"] = "deadline_calculator"
            result["output"] = await deadline_calculator.ainvoke({
                "obligation": st.obligation, "reference_date": state["today"]})
        else:
            result["tool"] = "search_ai_act"
            out = await rag_graph.ainvoke({"query": st.query, "question": state["question"]}, config)
            result["output"] = {"passages": out.get("relevant", []), "query": out.get("query"),
                                "retries": out.get("retries", 0), "grading": out.get("grading")}
            trace = out.get("trace", [])
    except Exception as e:  # a failing tool must not kill the whole answer
        result["error"] = f"{type(e).__name__}: {e}"
    return {"results": [result], "trace": trace,
            "_detail": {"id": state["id"], "kind": st.kind, "tool": result.get("tool"),
                        "error": result.get("error")}}


def _current_results(results: list[dict]) -> list[dict]:
    """A successful single-fine replan replaces the prior calculation, never a comparison."""
    fines = [r for r in results if r["kind"] == "fine" and not r.get("error")
             and "max_fine_eur" in (r.get("output") or {})]
    if len(fines) < 2 or len({r.get("round", 0) for r in fines}) != len(fines):
        return results
    if any((r.get("args") or {}).get("violation_type") == "gpai_provider" for r in fines):
        return results
    latest = max(fines, key=lambda r: r.get("round", 0))
    return [r for r in results if r not in fines or r is latest]


@traced("complete_evidence")
async def complete_evidence(state: AgentState) -> dict:
    """Join parallel results before optional evidence completion and synthesis."""
    original = sorted(state.get("results", []), key=lambda r: r["id"])
    results = _current_results(original)
    extra, detail = [], {}
    if get_settings().complete_evidence:
        try:
            extra, detail = await asyncio.to_thread(
                complete, get_store(), state["question"], results,
                max((r["id"] for r in results), default=-1) + 1, state.get("round", 0))
            detail["added_results"] = len(extra)
        except Exception as e:  # completion is an extra: never fail the answer over it
            logging.getLogger(__name__).warning("evidence completion failed: %s", e)
            detail["error"] = f"{type(e).__name__}: {e}"
    # The normal reducer appends. Replace only at the join so every downstream
    # consumer, including saved runs, gets the same active calculations.
    if results is not original:
        # The previous verdict checked a superseded calculation. Keep its diagnostics
        # in the trace, but don't ask the writer to restore the old fine.
        return {"results": Overwrite(results + extra), "verdict": {}, "_detail": detail}
    return {"results": extra, "_detail": detail}


# --------------------------------------------------------------------------- synthesize


def _repair_note(verdict: dict, previous: str) -> str:
    return ("\n\nYour previous answer was:\n" + previous +
            "\n\nA fact checker found these problems: " +
            "; ".join(verdict.get("unsupported_claims", [])) +
            "\nWrite the answer again, removing or correcting those claims. Do not "
            "mention the fact checker.")


def _is_grounded(state: AgentState) -> bool:
    """Resolve answer mode: per-question `grounded` flag overrides `quote_claims`."""
    grounded = state.get("grounded")
    return get_settings().quote_claims if grounded is None else grounded


@traced("synthesizer")
async def synthesizer(state: AgentState) -> dict:
    grounded = _is_grounded(state)
    results = state.get("results", [])
    evidence, labels = build_evidence(results, grounded=grounded)
    user = f"Question: {state['question']}\n\nEVIDENCE:\n{evidence}"
    verdict = state.get("verdict") or {}
    repairing = verdict.get("action") == "repair"
    # A replan fetches missing evidence, but the verifier may also have found errors in
    # the answer (a wrong citation or figure): the rewrite after the replan must fix them.
    carried = verdict.get("action") == "replan" and bool(verdict.get("unsupported_claims"))
    if repairing or carried:
        previous = state.get("answer", "")
        if state.get("claims"):
            previous = "\n".join(f"{i}. [{c['source']}] quote: \"{c['quote']}\" claim: {c['text']}"
                                 for i, c in enumerate(state["claims"], 1))
        user += _repair_note(verdict, previous)
    ctx = {"results": results}
    detail = {"evidence_chars": len(evidence), "labels": sorted(labels), "repair": repairing,
              "carried_problems": len(verdict.get("unsupported_claims") or []) if carried else 0,
              "grounded": grounded}
    if grounded:
        draft = await get_llm().structured(
            prompts.SYNTHESIZER_CLAIMS.format(today=state["today"]), user, Draft, ctx=ctx,
            fallback=None)
        if draft is not None and draft.claims:
            raw, gaps = split_uncovered([c.model_dump() for c in draft.claims],
                                        blank_if_none(draft.not_covered))
            claims = await asyncio.to_thread(check_claims, raw, labels)
            answer = render_claims(claims, gaps)
            detail.update(mode="claims", claims=len(claims),
                          quotes_found=sum(c["quote_found"] for c in claims),
                          context_flags=sum(bool(c.get("dropped_conditions") or c.get("exception_lead"))
                                            for c in claims))
            return {"answer": answer, "citations": extract_citations(answer), "claims": claims,
                    "_detail": detail}
        detail["claims_fallback"] = True  # malformed twice or empty: free text instead
        if had_truncated_call(Draft):
            detail["claims_fallback_reason"] = "truncated"
            logging.getLogger(__name__).warning("Claims writer output was truncated; falling back to free text")

    answer = await get_llm().text(prompts.SYNTHESIZER.format(today=state["today"]), user,
                                  ctx=ctx)
    detail["mode"] = "text"
    return {"answer": answer, "citations": extract_citations(answer), "claims": [],
            "_detail": detail}


# --------------------------------------------------------------------------- verify


@traced("verifier")
async def verifier(state: AgentState) -> dict:
    """Two checks, in code (check_answer) and by the model (claim support), then the action:
    accept, replan (evidence missing -> planner) or repair (wording -> synthesizer)."""
    results = state.get("results", [])
    evidence, labels = build_evidence(results, grounded=_is_grounded(state))
    answer, claims = state["answer"], state.get("claims") or []
    checks = check_answer(answer, state.get("citations", []), claims, evidence, labels, results,
                          state["question"], state.get("today", ""))

    shown = answer
    if claims:  # each claim next to the quote it rests on
        shown = "\n".join(f"{n}. {c['text']} [{c['source']}] (quote: \"{c['quote']}\")"
                           for n, c in enumerate(claims, 1))
    verdict = await get_llm().structured(
        prompts.VERIFIER,
        f"QUESTION:\n{state['question']}\n\nEVIDENCE:\n{evidence}\n\nANSWER:\n{shown}", Verdict,
        fallback=None)
    llm_checked = verdict is not None  # invalid output twice: only the code checks ran
    v = merge_verdict(verdict, checks, claims, labels)
    rnd = state.get("round", 0)
    v["action"] = decide_action(v["grounded"], v["missing_evidence"], rnd,
                                get_settings().max_revisions)

    update: dict = {"verdict": v, "_detail": v}
    if v["action"] in ("replan", "repair"):
        update["round"] = rnd + 1
    elif v["action"] == "give_up" and not labels:
        update.update(answer="I could not retrieve evidence to answer this question reliably.",
                      citations=[], claims=[])
    elif v["action"] == "give_up":
        update.update(finalize_unverified(answer, claims, v, checks.ungrounded, tool_outputs(results)))
    elif not llm_checked:
        update["answer"] = (answer + "\n\n> ℹ️ The automatic claim check was unavailable for "
                            "this answer; citations and tool figures were checked.")
    return update
