"""Main agent graph: guard, plan, execute in parallel, complete evidence, synthesize, verify.

  START -> guard -(out of scope)-> refuse -> END
              \\-(in scope)-> planner =Send=> run_subtask (x N, parallel) -> complete_evidence -> synthesizer -> verifier
                               ^                                                                    ^          |
                               |                                                                    |          |
                               +---- replan: evidence missing --------------------------------------+----------+
                                                                            repair: wording unsupported --------+
                                                                                                    accept -> END

complete_evidence is deterministic (no LLM): named provisions, tool legal bases and whole
enumerated lists the searches missed (aiact.graph.completion).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import date

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Overwrite, Send

from aiact.config import get_settings
from aiact.evidence import (
    TOOL_LABELS,
    answer_body,
    build_evidence,
    citation_valid,
    extract_citations,
)
from aiact.graph import prompts
from aiact.graph.completion import complete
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
    cap_pairs,
    claim_context_problems,
    drop_ungrounded,
    figure_labels,
    figures_in,
    find_ungrounded,
    mentions_amount,
    mentions_date,
    numeric_amounts,
    quote_found,
    render_claims,
    resolve_source,
    tier_misattributions,
)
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


def after_guard(state: AgentState) -> str:
    return "planner" if state["in_scope"] else "refuse"


# Terms that only make sense under the AI Act. The guard (a small model) refused an
# importer storage/transport question as logistics (EVAL_JOURNAL, external x17).
# Generic words (provider, AI, model) are left out so off-topic AI questions still go.
_ACT_TERMS = re.compile(
    r"\b(?:AI Act|Regulation \(EU\) 2024/1689|2024/1689|Digital Omnibus|2026/1744|"
    r"general[- ]purpose AI|GPAI|high[- ]risk AI|deployers?|importers?|"
    r"distributors?|authori[sz]ed representatives?|notified bod(?:y|ies)|"
    r"conformity assessments?|CE marking|post[- ]market monitoring|regulatory sandbox(?:es)?|"
    r"AI Office|AI literacy|Annex (?:I|III)\b)", re.I)


def names_act_terms(question: str) -> bool:
    return bool(_ACT_TERMS.search(question))


@traced("refuse")
async def refuse(state: AgentState) -> dict:
    return {"answer": prompts.REFUSAL, "citations": []}


# --------------------------------------------------------------------------- planner

_TURNOVER_BEFORE = re.compile(
    r"\b(?:turnover|revenue|sales)(?:\s+(?:of|is|was|at|around|about|approx\.?|"
    r"approximately|amounts? to|amounting to|for (?:the )?(?:last|preceding) (?:financial )?year))*\s*[:=]?\s*$", re.I)
_TURNOVER_AFTER = re.compile(
    r"\s*(?:in\s+|of\s+)?(?:(?:annual|worldwide|total|global)\s+)*(?:turnover|revenue|sales)\b", re.I)


def parse_turnover(text: str, proposed: float | None = None) -> float | None:
    """Prefer explicit turnover wording. For other phrasing, the planner's reading
    must match the single monetary amount in a turnover question."""
    tied, monetary = set(), set()
    for match, value in numeric_amounts(text):
        before, after = text[:match.start()], text[match.end():]
        if re.search(r"(?:[-−$£]|\bUSD|\bGBP|\bArt\.?|\bArticle)\s*$", before, re.I):
            continue
        if _TURNOVER_BEFORE.search(before) or _TURNOVER_AFTER.match(after):
            tied.add(value)
        if match["prefix"] or match["suffix"] or match["scale"]:
            monetary.add(value)
    if tied:
        return tied.pop() if len(tied) == 1 else None
    if proposed is not None and monetary == {proposed} and re.search(r"\b(?:turnover|revenue|sales)\b", text, re.I):
        return proposed
    return None


_COMPANY = r"(?:compan(?:y|ies)|business(?:es)?|enterprise[s]?|undertakings?|firms?|groups?|corporations?)"
_SIZE_PATTERNS = {
    "smc": r"\b(?:smcs?|(?:small )?mid[- ]?caps?)\b",
    "sme": rf"\b(?:smes?|start-?ups?|(?:small|medium|micro)(?:[- ]sized)? {_COMPANY})\b",
    "large": rf"\b(?:multinational|(?:large|big)(?:[- ]sized)? {_COMPANY})\b",
}


def parse_company_size(question: str) -> str | None:
    """Only company-size phrases count; an absent or ambiguous size needs a caveat."""
    sizes = {size for size, pattern in _SIZE_PATTERNS.items() if re.search(pattern, question, re.I)}
    return sizes.pop() if len(sizes) == 1 else None


def size_stated(question: str) -> bool:
    return parse_company_size(question) is not None


def subtask_key(st: Subtask) -> str:
    """Identity of a unit of work: a search by its query, a tool call by its arguments."""
    if st.kind == "search":
        return "search:" + st.query.lower().strip()
    args = st.model_dump(exclude={"kind", "query"}, exclude_none=True)
    return f"{st.kind}:" + json.dumps(args, sort_keys=True)


_FINE_AMOUNT_Q = re.compile(
    r"\b(?:maximum|max\.?|how (?:much|high)|amount|up to|highest)\b[^?.]{0,60}\b(?:fines?|penalt\w*)\b"
    r"|\b(?:fines?|penalt\w*)\b[^?.]{0,60}\b(?:maximum|how (?:much|high)|amount|up to)\b", re.I)


# Article 3(48) includes both of these authorities. Keep recipient, request and
# reply together: incorrect system output and a separate request are insufficient.
_AUTHORITY = (r"(?:(?:a|an|the|our|its|their) )?(?:notified bod(?:y|ies)|"
              r"(?:(?:national )?competent|market surveillance|notifying) authorit(?:y|ies))")
_BAD_INFO = (r"(?:incorrect|incomplete|misleading|inaccurate|false) "
             r"(?:information|data|figures|answers?|repl(?:y|ies)|responses?)")
_SUPPLIED = (r"(?:suppl(?:y|ied|ying)|provid(?:e|ed|ing)|submit(?:ted|ting)?|"
             r"send(?:ing)?|sent|gave|give|given|giving)")
_REPLY = r"(?:in (?:reply|response|answer) to|at|upon)"
_REQUEST = r"(?:(?:information|formal|written) )?requests?"
_AUTHORITY_REQUEST = (rf"(?:{_AUTHORITY}['’]s? {_REQUEST}|"
                      rf"(?:a |an |the )?{_REQUEST} (?:from|by|of) {_AUTHORITY})")
# A short subject can include a turnover or size, e.g. "an SME with €50m turnover".
_RESPONDENT = r"(?:(?:we|I|they)|(?:a|an|the|our) (?:[\w€.,-]+ ){0,8}[\w€.,-]+)"
# A named third-party recipient breaks the link with the request.
_REPLY_TARGET = rf"(?! to (?!(?:it|them|the authority|{_AUTHORITY})\b))"
_INFORMATION_REPLY = re.compile(
    # "incomplete information sent at the notifying authority's request"
    rf"\b{_BAD_INFO} (?:{_SUPPLIED} )?{_REPLY} {_AUTHORITY_REQUEST}\b"
    # "gave a notified body incomplete information in response to its request"
    rf"|\b(?:{_SUPPLIED} {_AUTHORITY} (?:with )?{_BAD_INFO}|{_BAD_INFO} (?:{_SUPPLIED} )?to {_AUTHORITY})"
    rf" {_REPLY} (?:its|their|a|the) {_REQUEST}\b(?! (?:from|by|of) )"
    # "in reply to a request from ... we supplied misleading data"
    rf"|\b{_REPLY} {_AUTHORITY_REQUEST},? (?:{_RESPONDENT} )?{_SUPPLIED} {_BAD_INFO}\b{_REPLY_TARGET}"
    rf"|\b(?:responded|replied) to {_AUTHORITY_REQUEST} with {_BAD_INFO}\b"
    # "the authority requested logs and we sent incomplete information"
    rf"|\b{_AUTHORITY} (?:requested|asked (?:us )?for) (?:\w+ ){{0,3}}\w+"
    rf"(?:,|,? (?:and|so|but)) {_RESPONDENT} (?:{_SUPPLIED}|replied with) {_BAD_INFO}\b"
    rf"{_REPLY_TARGET}",
    re.I)


def _information_reply(question: str) -> bool:
    return bool(_INFORMATION_REPLY.search(" ".join(question.split())))


_GENERAL_DATE = re.compile(
    r"\b(?:general application|(?:apply|applies) generally|generally (?:apply|applies)|as a whole)\b", re.I)
_ARTICLE_6_ROUTE = r"\bart(?:icle)?\.?\s*6\s*\([12]\)"
_CLASSIFICATION_QUESTION = re.compile(
    r"(?:\b(?:whether|(?:know|check|tell|determine) if)\b|(?:^|[.?!,:;–—]\s*|\band )"
    r"(?:is|are|does|do|would|could|will|can|should)\b)"
    r"(?:(?!\b(?:when|date|deadline)\b)(?:art\.|[^?.!;])){0,120}"
    rf"(?:\b(?:high[- ]risk|annex (?:III|I))\b|{_ARTICLE_6_ROUTE})", re.I)
_TIMING = re.compile(
    r"\b(?:(?:apply|applicable)(?! to\b)|start(?!-up)|(?:take|in) effect|202\d(?!/))\b", re.I)


def _asks_classification(question: str) -> bool:
    if re.search(r"\b(?:non[- ]|not )high[- ]risk\b", question, re.I):
        return True
    # Keep timing cues local: "Is it high-risk, and when do duties start?"
    # asks about classification even though the second clause asks for a date.
    clauses = re.split(r"(?<!\bart)[.?!,;]|\band when\b", question, flags=re.I)
    return any(_CLASSIFICATION_QUESTION.search(c.strip()) and not _TIMING.search(c)
               for c in clauses)


def _annex_deadline(question: str, subtasks: list[Subtask]) -> str | None:
    """Narrow a generic date only when the high-risk route is unambiguous."""
    question = " ".join(question.split())
    if (_GENERAL_DATE.search(question) or _asks_classification(question)
            or not re.search(r"\b(?:high[- ]risk|risk (?:class\w*|categor\w*|level)|annex (?:III|I))\b"
                             rf"|{_ARTICLE_6_ROUTE}",
                             question, re.I)):
        return None
    text = " ".join([question, *(t.query for t in subtasks if t.kind == "search")])
    routes = {route for route, pattern in (
        ("high_risk_annex_iii", r"\bannex III\b|\bart(?:icle)?\.?\s*6\s*\(2\)"),
        ("high_risk_annex_i", r"\bannex I\b|\bart(?:icle)?\.?\s*6\s*\(1\)"),
    ) if re.search(pattern, text, re.I)}
    return routes.pop() if len(routes) == 1 else None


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
    expanded = []
    single_fine = sum(st.kind == "fine" for st in subtasks) == 1
    for st in subtasks:
        if st.kind == "fine":
            turnover = parse_turnover(question, st.annual_turnover_eur)
            if (single_fine and st.violation_type in (None, "operator_obligation")
                    and _information_reply(question)):
                st = st.model_copy(update={"violation_type": "incorrect_information"})
            if turnover is None or not st.violation_type:
                expanded.extend([fine_tiers_step(), Subtask(kind="search", query=st.query or question)])
                continue
            size = parse_company_size(question) or "large"
            st = st.model_copy(update={"annual_turnover_eur": turnover, "company_size": size,
                                       "query": f"maximum fine ({st.violation_type}, {size})"})
        elif st.kind == "deadline" and st.obligation == "general_application":
            if route := _annex_deadline(question, subtasks):
                st = st.model_copy(update={"obligation": route, "query": f"application date: {route}"})
        elif st.kind == "deadline" and st.obligation not in SCHEDULE:
            st = Subtask(kind="search", query=st.query or question)
        expanded.append(st)
    unique = {}
    for st in expanded:
        unique.setdefault(subtask_key(st), st)
    plan = list(unique.values())[:max_n]
    if _FINE_AMOUNT_Q.search(question) and not any(st.kind == "fine" for st in plan):
        fine = next((st for st in expanded if st.kind == "fine"), None)
        plan = [fine or fine_tiers_step(), *plan][:max_n]
    return plan or [Subtask(kind="search", query=question)]


def add_question_search(subtasks: list[Subtask], question: str, max_n: int) -> list[Subtask]:
    """Also search with the user's own words. The planner's rewritten query can name the
    wrong article (it searched Article 113 for the sandbox date in Article 57), while
    single-shot RAG on the question found it (EVAL_JOURNAL, "Agent versus plain RAG").
    Added only when the plan has room and no search with that query yet."""
    extra = Subtask(kind="search", query=question[:300])
    keys = {subtask_key(t) for t in subtasks}
    if len(subtasks) >= max_n or subtask_key(extra) in keys:
        return subtasks
    return [*subtasks, extra]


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


def fan_out(state: AgentState) -> list[Send]:
    """Map step: one independent run_subtask per planned subtask, run in parallel.
    Results are merged by the `results` reducer and re-sorted by id before synthesis,
    so completion order never leaks into prompts."""
    base = max((r["id"] for r in state.get("results", [])), default=-1) + 1
    return [Send("run_subtask", SubtaskState(question=state["question"], today=state["today"],
                                             round=state.get("round", 0), id=base + i,
                                             subtask=st))
            for i, st in enumerate(state["plan"])]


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
    """Consult the full provision because an exception can start in a previous chunk."""
    try:
        return get_store().article_text(label)
    except Exception as e:  # no index (tests, first start): fall back to the retrieved text
        logging.getLogger(__name__).warning("Cannot read provision %s: %s", label, e)
        return None


def check_claims(claims: list[dict], labels: dict[str, str]) -> list[dict]:
    """Code checks per claim: the source is an evidence label, and the quote is in that
    source's text."""
    out = []
    full_texts = {}
    for c in claims:
        label = resolve_source(c.get("source", ""), labels)
        found = label is not None and quote_found(c.get("quote", ""), labels[label])
        # a real quote can still be misused: the claim drops its condition (q13), or the
        # quote is an item of an exception list stated as a rule (q02)
        if found and label not in full_texts:
            full_texts[label] = (labels[label] if label in TOOL_LABELS.values()
                                 else _full_text(label) or labels[label])
        ctx = (claim_context_problems(c["quote"], c["text"], full_texts[label])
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
                                        _blank_if_none(draft.not_covered))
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


def claim_problems(claims: list[dict]) -> list[str]:
    problems = []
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
    return problems


def finalize_unverified(answer: str, claims: list[dict], v: dict, ungrounded: set,
                        tool_outputs: list[dict]) -> dict:
    """Remove unsupported statements after the revision budget is spent."""
    update = {}
    keep = set().union(*(figures_in(o.get("explanation", "")) for o in tool_outputs))
    if claims:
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
        not_covered = answer.partition("\n\nNot covered by the sources: ")[2]
        answer = render_claims(kept, not_covered)
        # unsourced figures that went with the dropped claims
        removed = sorted(figure_labels(ungrounded - figures_in(answer)))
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
    else:
        answer, removed = drop_ungrounded(answer, ungrounded, keep)
    v["removed_figures"] = removed
    if removed:
        v["unsupported_claims"] = [c for c in v["unsupported_claims"]
                                   if not any(f"figure {x} " in c for x in removed)]
        if not claims:
            answer += ("\n\n> ℹ️ Removed a statement with a figure not found in the sources: "
                       + ", ".join(removed) + ".")
    issues = "; ".join(v["unsupported_claims"]) or v["missing_evidence"]
    if not issues and not v["code_problems"]:
        issues = "the claim checker did not confirm the answer"
    if issues:
        answer += ("\n\n> ⚠️ Not every statement above could be verified against the "
                   f"sources: {issues}")
    update["answer"] = answer
    update["citations"] = extract_citations(answer_body(answer))
    return update


@traced("verifier")
async def verifier(state: AgentState) -> dict:
    """Two checks: deterministic (every citation must be an evidence label; tool numbers
    must appear unchanged) and an LLM claim-support check. It then chooses the action:
    accept, replan (evidence missing -> planner) or repair (wording -> synthesizer)."""
    s = get_settings()
    results = state.get("results", [])
    evidence, labels = build_evidence(results, grounded=_is_grounded(state))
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
    problems.extend(claim_problems(claims))
    # every amount, percentage and date must be in the evidence, a tool result or the
    # question (q01, Run 11: an invented "turnover >EUR 150M" threshold)
    tool_outputs = [r.get("output") or {} for r in results if r["kind"] in TOOL_LABELS]
    sources = [evidence, state["question"]]
    ungrounded = find_ungrounded(answer, sources, tool_outputs, state.get("today", ""))
    ungrounded_labels = figure_labels(ungrounded)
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
        fallback=None)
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
    if not labels:
        v["missing_evidence"] = "no evidence was retrieved; search for the question's legal basis"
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
    elif v["action"] == "give_up" and not labels:
        update.update(answer="I could not retrieve evidence to answer this question reliably.",
                      citations=[], claims=[])
    elif v["action"] == "give_up":
        update.update(finalize_unverified(answer, claims, v, ungrounded, tool_outputs))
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
    g.add_node("complete_evidence", complete_evidence)
    g.add_node("synthesizer", synthesizer)
    g.add_node("verifier", verifier)

    g.add_edge(START, "guard")
    g.add_conditional_edges("guard", after_guard, ["planner", "refuse"])
    g.add_edge("refuse", END)
    g.add_conditional_edges("planner", fan_out, ["run_subtask"])
    g.add_edge("run_subtask", "complete_evidence")
    g.add_edge("complete_evidence", "synthesizer")
    g.add_edge("synthesizer", "verifier")
    g.add_conditional_edges("verifier", after_verify, ["planner", "synthesizer", END])
    return g.compile(checkpointer=checkpointer, name="aiact_agent")


graph = build_graph()
