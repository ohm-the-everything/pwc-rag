"""Plan repair: what code reads from the question, and the fixes it makes to the planner's output.

Pure functions, no model and no index. The planner node (aiact.graph.nodes) calls
validate_plan on every plan the model writes, and add_question_search on the first one when
QUESTION_SEARCH is on.
"""

from __future__ import annotations

import json
import re

from aiact.graph.state import Subtask
from aiact.grounding import numeric_amounts
from aiact.tools.deadlines import SCHEDULE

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
