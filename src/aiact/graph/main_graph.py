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
import logging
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
    Draft,
    GuardDecision,
    Plan,
    SearchStep,
    Subtask,
    SubtaskState,
    Verdict,
)
from aiact.graph.tracing import traced
from aiact.grounding import (
    drop_ungrounded,
    figures_in,
    find_ungrounded,
    quote_found,
    claim_context_problems,
    render_claims,
    resolve_source,
    tier_misattributions,
    ungrounded_figures,
)
from aiact.llm import CITATION_RE, get_llm, had_truncated_call
from aiact.retrieval.store import get_store
from aiact.tools.deadlines import SCHEDULE, deadline_calculator
from aiact.tools.fines import fine_calculator, fine_tiers

MAX_PASSAGES_PER_SEARCH = 4
MAX_LINKED_PER_SEARCH = 4  # linked amendments / base articles
# Whole chunks (<= 1500 chars by construction). Truncating at 1100 once cut the inserted
# Art. 99(6a) out of the evidence and made the verifier reject a correct SMC answer (q04).
# Prefill is ~28x cheaper per token than decode here (~1000 vs ~35 tok/s), so full text
# costs about a second per call: accepted for correctness.
EVIDENCE_CHARS = 1600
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

_SCALE = {"bn": 1e9, "billion": 1e9, "b": 1e9, "m": 1e6, "mn": 1e6, "million": 1e6,
          "k": 1e3, "thousand": 1e3}
_AMOUNT = re.compile(
    r"(?<![\w.,])(?:€\s*|eur\s*|euros?\s*)?(\d+(?:[.,]\d+)?)\s*"
    r"(bn|billion|b|mn|million|m|k|thousand)?(?![\w])(?:\s*(?:€|eur|euros?)\b)?", re.I)
_TURNOVER = re.compile(r"turnover|revenue|sales", re.I)


def parse_turnover(text: str) -> float | None:
    """Fallback when the planner leaves annual_turnover_eur empty: the money amount the
    question ties to turnover ('€2bn turnover', 'turnover of EUR 300 million'). An
    amount that is not next to turnover wording (e.g. 'a €15m fine') is not used, and
    neither is any amount when several are tied to turnover (ambiguous)."""
    found = set()
    for m in _AMOUNT.finditer(text):
        if not m[2] and not re.search(r"€|eur", m[0], re.I):
            continue  # a bare number ('Article 26', '2 December') is not money
        # only the words between this amount and the neighbouring amounts count
        before = re.split(r"[€\d]", text[max(0, m.start() - 30):m.start()])[-1]
        after = re.split(r"[€\d]", text[m.end():m.end() + 25])[0]
        if _TURNOVER.search(after) or re.search(
                r"(?:turnover|revenue|sales)(?:\s+(?:of|is|was|at|around|about|approx\.?|"
                r"approximately|amounting to))?\s*[:=]?\s*$", before, re.I):
            found.add(float(m[1].replace(",", ".")) * _SCALE.get((m[2] or "").lower(), 1))
    return found.pop() if len(found) == 1 else None


def turnover_stated(question: str, value: float) -> bool:
    """Did the question state this turnover? Guards against a planner-invented figure.
    Whole amounts only: 2,000,000 must not match the '2' of 'Article 2'."""
    digits = re.sub(r"(?<=\d)[ ,.\u00a0\u202f](?=\d{3}\b)", "", question)
    if re.search(rf"(?<![\d.,]){value:.0f}(?![\d])", digits):
        return True
    for m in _AMOUNT.finditer(question):
        if m[2] and abs(float(m[1].replace(",", ".")) * _SCALE[m[2].lower()] - value) < 1:
            return True
    return False


_SIZE_WORDS = re.compile(r"\b(?:smes?|small|medium|micro|start-?ups?|smcs?|mid-?caps?|large|"
                         r"big|multinational|enterprise|undertaking)\b", re.I)


def size_stated(question: str) -> bool:
    return _SIZE_WORDS.search(question) is not None


def subtask_key(st: Subtask | dict) -> str:
    """Identity of a unit of work: a search by its query, a tool call by its arguments."""
    d = st if isinstance(st, dict) else st.model_dump()
    if d.get("kind") == "search":
        return "search:" + (d.get("query") or "").lower().strip()
    args = {k: d.get(k) for k in ("violation_type", "annual_turnover_eur", "company_size",
                                  "obligation") if d.get(k) is not None}
    return f"{d.get('kind')}:" + json.dumps(args, sort_keys=True)


_FINE_AMOUNT_Q = re.compile(
    r"\b(?:maximum|max\.?|how (?:much|high)|amount|up to|highest)\b[^?.]{0,60}\b(?:fines?|penalt\w*)\b"
    r"|\b(?:fines?|penalt\w*)\b[^?.]{0,60}\b(?:maximum|how (?:much|high)|amount|up to)\b", re.I)


def fine_tiers_step() -> Subtask:
    """A fine subtask without arguments: run_subtask answers it with all tiers."""
    return Subtask(kind="fine", query="maximum fine tiers (Art. 99, Art. 101)")


def validate_plan(subtasks: list[Subtask], question: str, max_n: int) -> list[Subtask]:
    """Repair what a small model gets wrong:
    * a fine call without a stated turnover or breach becomes the fine-tier overview
      (all tiers, exact) plus a search, instead of a guessed figure
    * a question asking for a fine amount always gets a fine step
    * a deadline call with an unknown obligation becomes a search
    * duplicates are dropped; an empty plan becomes one search."""
    out: list[Subtask] = []
    seen: set[str] = set()
    expanded: list[Subtask] = []
    for st in subtasks:
        if st.kind == "fine":
            parsed = parse_turnover(question)
            if parsed is not None:  # a figure in the question wins over the model's reading
                st.annual_turnover_eur = parsed
            elif st.annual_turnover_eur is not None and not turnover_stated(
                    question, st.annual_turnover_eur):
                st.annual_turnover_eur = None  # invented by the planner: don't compute with it
            if not st.violation_type or st.annual_turnover_eur is None:
                expanded += [fine_tiers_step(), Subtask(kind="search", query=st.query or question)]
                continue
        expanded.append(st)
    if _FINE_AMOUNT_Q.search(question) and not any(st.kind == "fine" for st in expanded):
        expanded.insert(0, fine_tiers_step())
    for st in expanded:
        if st.kind == "fine":
            parsed = parse_turnover(question)
            if parsed is not None:  # a figure in the question wins over the model's reading
                st.annual_turnover_eur = parsed
            elif st.annual_turnover_eur is not None and not turnover_stated(
                    question, st.annual_turnover_eur):
                st.annual_turnover_eur = None  # invented by the planner: don't compute with it
            if st.violation_type and st.annual_turnover_eur is not None:
                st.company_size = st.company_size or "large"
        if st.kind == "deadline" and st.obligation not in SCHEDULE:
            st = Subtask(kind="search", query=st.query or question)
        key = subtask_key(st)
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
    succeeded = [r for r in state.get("results", []) if not r.get("error")]
    if replanning:
        done = [f"{r['kind']}: {r['query']}" for r in succeeded]
        user += "\n\n" + prompts.REPLAN.format(feedback=verdict.get("missing_evidence", ""),
                                               done="; ".join(done))
    plan = await get_llm().structured(
        system, user, Plan, ctx={"question": state["question"], "replan": replanning},
        fallback=Plan(subtasks=[SearchStep(kind="search", query=state["question"])]))
    subtasks = validate_plan(plan.to_subtasks(), state["question"], s.max_subtasks)
    if replanning:  # only new work: never re-run a subtask that already succeeded
        done_keys = {r["key"] for r in succeeded if r.get("key")}
        subtasks = [t for t in subtasks if subtask_key(t) not in done_keys]
        if not subtasks:  # nothing new planned: search for what the verifier said is missing
            gap = (verdict.get("missing_evidence") or state["question"])[:300]
            subtasks = [Subtask(kind="search", query=gap)]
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
    result = {"id": state["id"], "round": state["round"], "kind": st.kind, "query": st.query,
              "key": subtask_key(st), "args": st.model_dump(exclude_none=True)}
    trace: list = []
    try:
        if st.kind == "fine" and (st.violation_type is None or st.annual_turnover_eur is None):
            result["tool"] = "fine_calculator"
            result["output"] = fine_tiers()
        elif st.kind == "fine":
            result["tool"] = "fine_calculator"
            args = {"violation_type": st.violation_type,
                    "annual_turnover_eur": st.annual_turnover_eur}
            result["output"] = await fine_calculator.ainvoke(
                {**args, "company_size": st.company_size or "large"})
            if not size_stated(state["question"]):
                # the size can reverse the rule (higher vs lower cap): say so, with the SME cap
                sme = await fine_calculator.ainvoke({**args, "company_size": "sme"})
                result["output"]["assumption"] = (
                    "The question does not state the company size; this assumes a large "
                    f"undertaking. For an SME the lower amount applies: maximum "
                    f"EUR {sme['max_fine_eur']:,.0f} (Art. 99(6)).")
                result["output"]["explanation"] += " " + result["output"]["assumption"]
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


_REFINEMENT = re.compile(r"^\((\d+[a-z]?)\)(?:\([a-z0-9]+\))*(?:,? (?:first|second|third) "
                         r"subparagraph)?$")


def citation_valid(cited: str, labels: set[str] | dict[str, str]) -> bool:
    """Exact label, or a paragraph refinement of one ('AI Act Article 26(2)'). When the
    evidence texts are given (label -> text), the paragraph must exist in that text."""
    if cited in labels:
        return True
    for lab in labels:
        if cited.startswith(lab + "(") and (m := _REFINEMENT.match(cited[len(lab):])):
            if not isinstance(labels, dict):
                return True
            if re.search(rf"(?:^|\n){re.escape(m[1])}\.\s", labels[lab]):
                return True
    return False


# --------------------------------------------------------------------------- synthesize


def build_evidence(results: list[dict]) -> tuple[str, dict[str, str]]:
    """Render subtask results as labelled evidence blocks. Returns the text and the valid
    labels, each mapped to the evidence text shown under it."""
    blocks, labels, seen = [], {}, set()
    for r in sorted(results, key=lambda r: r["id"]):
        if r.get("error"):
            blocks.append(f"(subtask '{r['query']}' failed: {r['error']})")
            continue
        out = r.get("output", {})
        if r["kind"] in TOOL_LABELS:
            label = TOOL_LABELS[r["kind"]]
            text = out.get("explanation", json.dumps(out))
            labels[label] = labels.get(label, "") + "\n" + text
            blocks.append(f"[{label}] {text}")
            continue
        passages = out.get("passages", [])
        base = [p for p in passages if not p.get("linked")][:MAX_PASSAGES_PER_SEARCH]
        linked = [p for p in passages if p.get("linked")][:MAX_LINKED_PER_SEARCH]
        for p in base + linked:
            if p["id"] in seen:
                continue
            seen.add(p["id"])
            labels[p["citation"]] = labels.get(p["citation"], "") + "\n" + p["text"][:EVIDENCE_CHARS]
            title = f" ({p['title']})" if p.get("title") and p["doc_type"] != "amendment" else ""
            weak = " (low relevance)" if p.get("weak") else ""
            blocks.append(f"[{p['citation']}]{title}{weak}\n{p['text'][:EVIDENCE_CHARS]}")
    return "\n\n".join(blocks), labels


_NO_SOURCE = re.compile(r"^\W*(?:not[ _]covered|none|n/?a|no source|missing|unknown|question)?\W*$", re.I)


def split_uncovered(claims: list[dict], not_covered: str) -> tuple[list[dict], str]:
    """The writer sometimes files 'the evidence does not say X' as a claim with no real
    source ('not_covered'). That is a gap, not a claim: move it to not_covered."""
    kept, gaps = [], [not_covered.strip()] if not_covered.strip() else []
    for c in claims:
        if _NO_SOURCE.match(c.get("source") or ""):
            gaps.append(c["text"].strip())
        else:
            kept.append(c)
    return kept, " ".join(gaps)


def _full_text(label: str) -> str | None:
    """The whole provision behind an evidence label, for reading a quote in context; None
    when the index has no such citation (Omnibus labels, tools) or is not available."""
    try:
        return get_store().article_text(label)
    except Exception as e:  # no index (tests, first start): fall back to the retrieved text
        print(f"article_text({label!r}) unavailable: {type(e).__name__}: {e}")
        return None


def check_claims(claims: list[dict], labels: dict[str, str]) -> list[dict]:
    """Code checks per claim: the source is an evidence label, and the quote is in that
    source's text."""
    out = []
    for c in claims:
        label = resolve_source(c.get("source", ""), labels)
        found = label is not None and quote_found(c.get("quote", ""), labels[label])
        # a real quote can still be misused: the claim drops its condition (q13), or the
        # quote is an item of an exception list stated as a rule (q02)
        ctx = (claim_context_problems(c.get("quote", ""), c.get("text", ""),
                                      _full_text(label) or labels[label])
               if found else {"dropped_conditions": [], "exception_lead": None})
        out.append({**c, "source": label or c.get("source", ""), "source_valid": label is not None,
                    "quote_found": found, **ctx})
    return out


def _repair_note(verdict: dict, previous: str) -> str:
    return ("\n\nYour previous answer was:\n" + previous +
            "\n\nA fact checker found these problems: " +
            "; ".join(verdict.get("unsupported_claims", [])) +
            "\nWrite the answer again, removing or correcting those claims. Do not "
            "mention the fact checker.")


@traced("synthesizer")
async def synthesizer(state: AgentState) -> dict:
    evidence, labels = build_evidence(state.get("results", []))
    user = f"Question: {state['question']}\n\nEVIDENCE:\n{evidence}"
    verdict = state.get("verdict") or {}
    repairing = verdict.get("action") == "repair"
    if repairing:
        previous = state.get("answer", "")
        if state.get("claims"):
            previous = "\n".join(f"{i}. [{c['source']}] quote: \"{c['quote']}\" claim: {c['text']}"
                                 for i, c in enumerate(state["claims"], 1))
        user += _repair_note(verdict, previous)
    ctx = {"question": state["question"], "evidence": evidence,
           "results": state.get("results", [])}
    detail = {"evidence_chars": len(evidence), "labels": sorted(labels), "repair": repairing}

    grounded = state.get("grounded")
    if grounded is None:
        grounded = get_settings().quote_claims
    detail["grounded"] = grounded
    if grounded:
        draft = await get_llm().structured(
            prompts.SYNTHESIZER_CLAIMS.format(today=state["today"]), user, Draft, ctx=ctx,
            fallback=None)
        if draft is not None and draft.claims:
            raw, gaps = split_uncovered([c.model_dump() for c in draft.claims],
                                        _blank_if_none(draft.not_covered))
            claims = check_claims(raw, labels)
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


def _norm(text: str) -> str:
    return re.sub(r"[\s\u00a0\u202f]+", " ", text.lower())


def _has(t: str, form: str) -> bool:
    """`form` occurs in `t` as a whole token: '60 million' must not match '160 million'."""
    return re.search(rf"(?<![\w.,]){re.escape(form)}(?![\w]|[.,]\d)", t) is not None


def amounts_in(text: str) -> set[float]:
    """Every euro amount written in the text, normalised to a number:
    'EUR 35 000 000', '€35,000,000', '35 million', '€35m', '1.5 billion', '€2bn'."""
    t = _norm(text)
    t = re.sub(r"(?<=\d)[ ,](?=\d{3}(?!\d))", "", t)  # 35 000 000 / 35,000,000 -> 35000000
    out = set()
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(billion|bn|million|m|mn)?(?![\w%])", t):
        scale = {"billion": 1e9, "bn": 1e9, "million": 1e6, "m": 1e6, "mn": 1e6}.get(m[2] or "", 1)
        out.add(round(float(m[1]) * scale, 2))
    return out


def mentions_amount(text: str, eur: float) -> bool:
    """'60,000,000', '60 000 000', '60 million', '€60m', '60.0 million' all count;
    '160 million' does not."""
    return round(eur, 2) in amounts_in(text)


def mentions_date(text: str, iso: str) -> bool:
    d, t = date.fromisoformat(iso), _norm(text)
    forms = {iso, f"{d:%-d %B %Y}", f"{d:%-d %b %Y}", f"{d:%B %-d, %Y}", f"{d:%-d.%-m.%Y}"}
    return any(_has(t, f.lower()) for f in forms)


_CAP_PAIR = re.compile(r"((?:eur|€)\s*[\d][\d ,.]*(?:\s*(?:million|billion|m|bn))?)"
                       r"[^.\n%]{0,90}?(\d+(?:\.\d+)?)\s?%")


def cap_pairs(text: str) -> set[tuple[float, float]]:
    """Fine caps written as '<EUR amount> ... or <n>%' -> {(amount, n)}."""
    out = set()
    for m in _CAP_PAIR.finditer(_norm(text)):
        amounts = amounts_in(m[1])
        if amounts:
            out.add((max(amounts), float(m[2])))
    return out


_NONE_LIKE = re.compile(r"^\W*(none|null|n/?a|nil|nothing|no|0|\[\]|-|empty)?\W*$", re.I)


# "None. All claims are supported ..." - an empty answer followed by an explanation.
# Not "None of the evidence states X", which is a real finding.
_NONE_THEN_TEXT = re.compile(
    r"^\W*(?:none|n/?a|nothing(?: is)? missing|no (?:evidence is )?missing(?: evidence)?)"
    r"\s*(?:[.;:!\u2013\u2014-]|$)", re.I)


_HEDGE = re.compile(r"\b(?:however|but|although|except|not|no|missing|unsupported|lacks?|"
                    r"absent|incorrect|wrong|contradict\w*|unclear)\b|n't", re.I)


def _blank_if_none(text: str) -> str:
    """The model writes 'None', '0' or '[]' into a field it was told to leave empty, or
    'None.' followed by an explanation that nothing is missing."""
    text = text or ""
    if _NONE_LIKE.match(text):
        return ""
    m = _NONE_THEN_TEXT.match(text)
    # "None. All claims are supported." is empty; "None. However X is not supported."
    # is a finding, so any hedge or negation after the "None" keeps the text
    if m and not _HEDGE.search(text[m.end():]):
        return ""
    return text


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
    if not labels:
        problems.append("no evidence was retrieved")
    elif not cited:
        problems.append("answer has no citations")
    # a fine cap stated as 'EUR X or n%' must be a pair the evidence states (q16: 35m or 3%)
    # (only amounts the evidence states as caps are compared: "EUR 40m turnover ... 7%" is
    # a turnover, not a cap)
    known = cap_pairs(evidence)
    cap_amounts = {a for a, _ in known}
    for amount, pct in sorted(cap_pairs(answer) - known):
        if amount in cap_amounts:
            problems.append(f"fine cap 'EUR {amount:,.0f} or {pct:g}%' does not match the evidence")
    claims = state.get("claims") or []
    for n, c in enumerate(claims, 1):
        if not c["source_valid"]:
            problems.append(f"claim {n}: source [{c['source']}] is not an evidence label")
        elif not c["quote_found"]:
            problems.append(f"claim {n}: its quote is not in [{c['source']}] word for word")
        else:
            for cond in c.get("dropped_conditions") or []:
                problems.append(f"claim {n}: drops a condition of its quote: \"{cond}\"; "
                                "state the claim with that condition")
            if c.get("exception_lead"):
                problems.append(f"claim {n}: its quote is an item of an exception "
                                f"(\"{c['exception_lead']}\"); say it is an exception, "
                                "not the rule, or drop the claim")
    # every amount, percentage and date must be in the evidence, a tool result or the
    # question (q01, Run 11: an invented "turnover >EUR 150M" threshold)
    tool_outputs = [r.get("output") or {} for r in results if r["kind"] in TOOL_LABELS]
    sources = [evidence, state["question"]]
    ungrounded = find_ungrounded(answer, sources, tool_outputs, state.get("today", ""))
    ungrounded_labels = ungrounded_figures(answer, sources, tool_outputs, state.get("today", ""))
    for label in ungrounded_labels:
        problems.append(f"the figure {label} is not in the evidence, a tool result or the question")
    # a fine cap tied to a provision of another penalty tier
    problems += tier_misattributions(answer)
    for r in results:  # tool figures must survive into the answer unchanged
        out = r.get("output") or {}
        if (r["kind"] == "fine" and "max_fine_eur" in out  # not the tier overview
                and not mentions_amount(answer, out["max_fine_eur"])):
            problems.append(f"fine amount EUR {out['max_fine_eur']:,.0f} not stated")
        if r["kind"] == "deadline" and out and not mentions_date(answer, out["applies_from"]):
            problems.append(f"date {out['applies_from']} not stated")

    shown = answer
    if claims:  # each claim next to the quote it rests on
        shown = "\n".join(f"{n}. {c['text']} [{c['source']}] (quote: \"{c['quote']}\")"
                           for n, c in enumerate(claims, 1))
    verdict = await get_llm().structured(
        prompts.VERIFIER,
        f"QUESTION:\n{state['question']}\n\nEVIDENCE:\n{evidence}\n\nANSWER:\n{shown}", Verdict,
        ctx={"answer": answer, "evidence": evidence}, fallback=None)
    llm_checked = verdict is not None  # invalid output twice: only the code checks ran
    verdict = verdict or Verdict(grounded=True)
    v = verdict.model_dump()
    v["llm_checked"] = llm_checked
    v["missing_evidence"] = _blank_if_none(v["missing_evidence"])
    # a flagged claim written into missing_evidence ("3: ...", "flagged_claims") is an
    # unsupported claim (wording: repair), not missing evidence (replan)
    if claims and re.match(r"^\s*(?:\d+\s*[:.)]|flagged)", v["missing_evidence"], re.I):
        if not re.match(r"^\s*flagged\w*\s*$", v["missing_evidence"], re.I):
            v["unsupported_claims"].append(v["missing_evidence"])
        v["missing_evidence"] = ""
    v["unsupported_claims"] = [c for c in v["unsupported_claims"] if _blank_if_none(c)]
    v["invalid_citations"] = invalid
    v["ungrounded_figures"] = ungrounded_labels
    v["code_problems"] = problems
    v["unsupported_claims"] = v["unsupported_claims"] + problems
    # the model's flags count even when it also says grounded=true
    v["grounded"] = (v["grounded"] and not v["unsupported_claims"]
                     and not v["missing_evidence"].strip())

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
        # an invented figure is removed rather than shown with a warning, unless its
        # sentence also carries a tool result (which must stay)
        keep = set().union(*(figures_in(o.get("explanation", "")) for o in tool_outputs))
        if claims:
            # a claim goes if its quote is not in its source, or it states an unsourced
            # figure (unless it also carries a tool figure, which must stay)
            kept, dropped = [], []
            for c in claims:
                figs = figures_in(c["text"])
                if (not c["quote_found"] or c.get("exception_lead")
                        or (figs & ungrounded and not figs & keep)):
                    dropped.append(c)
                elif c.get("dropped_conditions"):
                    # the claim is too broad but its quote is right: show the law's words
                    kept.append({**c, "text": f"{c['text']} (in the law's words: "
                                              f"\"{c['quote']}\")"})
                else:
                    kept.append(c)
            not_covered = answer.split("\n\nNot covered by the sources: ", 1)[1:]
            answer = render_claims(kept, not_covered[0] if not_covered else "")
            # unsourced figures that went with the dropped claims
            removed = sorted({f for c in dropped for f in ungrounded_figures(c["text"], [], [])}
                             & set(ungrounded_labels))
            v["removed_claims"] = [c["text"] for c in dropped]
            v["unsupported_claims"] = [
                x for x in v["unsupported_claims"]
                if not re.match(r"claim \d+: (?:its quote|source|drops a condition)", x)]
            if dropped:
                answer += (f"\n\n> ℹ️ Removed {len(dropped)} statement(s) that the checks "
                           "could not confirm against the source text"
                           + (f", including the figure(s) {', '.join(removed)}" if removed else "")
                           + ".")
            update["claims"] = kept
            removed = []  # reported above
        else:
            answer, removed = drop_ungrounded(answer, ungrounded, keep)
        v["removed_figures"] = removed
        if removed:
            v["unsupported_claims"] = [c for c in v["unsupported_claims"]
                                       if not any(f"figure {x} " in c for x in removed)]
            answer += ("\n\n> ℹ️ Removed a statement with a figure not found in the sources: "
                       + ", ".join(removed) + ".")
        issues = "; ".join(v["unsupported_claims"]) or v["missing_evidence"]
        if issues:
            answer += ("\n\n> ⚠️ Not every statement above could be verified against the "
                       f"sources: {issues}")
        update["answer"] = answer
        update["citations"] = extract_citations(answer)
    elif not llm_checked:
        update["answer"] = (answer + "\n\n> ℹ️ The automatic claim check was unavailable for "
                            "this answer; citations and tool figures were checked.")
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
