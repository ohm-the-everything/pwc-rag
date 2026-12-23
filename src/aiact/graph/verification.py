"""Answer checks in code: claims, citations, figures, and what happens after the verdict.

No model is called here. The verifier node (aiact.graph.nodes) runs check_answer, asks the
model for its verdict, joins the two with merge_verdict and picks the next step with
decide_action.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from aiact.evidence import TOOL_LABELS, answer_body, citation_valid, extract_citations
from aiact.graph.state import Verdict
from aiact.grounding import (
    cap_pairs,
    claim_context_problems,
    drop_ungrounded,
    figure_labels,
    figures_in,
    find_ungrounded,
    mentions_amount,
    mentions_date,
    quote_found,
    render_claims,
    resolve_source,
    tier_misattributions,
)
from aiact.retrieval.store import get_store

# --------------------------------------------------------------------------- claims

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


_NONE_LIKE = re.compile(r"^\W*(none|null|n/?a|nil|nothing|no|0|\[\]|-|empty)?\W*$", re.I)


# "None. All claims are supported ..." - an empty answer followed by an explanation.
# Not "None of the evidence states X", which is a real finding.
_NONE_THEN_TEXT = re.compile(
    r"^\W*(?:none|n/?a|nothing(?: is)? missing|no (?:evidence is )?missing(?: evidence)?)"
    r"\s*(?:[.;:!\u2013\u2014-]|$)", re.I)


_HEDGE = re.compile(r"\b(?:however|but|although|except|not|no|missing|unsupported|lacks?|"
                    r"absent|incorrect|wrong|contradict\w*|unclear)\b|n't", re.I)


def blank_if_none(text: str) -> str:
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


# --------------------------------------------------------------------------- answer


@dataclass
class CodeChecks:
    problems: list[str]
    invalid_citations: list[str]
    ungrounded: set


def tool_outputs(results: list[dict]) -> list[dict]:
    return [r.get("output") or {} for r in results if r["kind"] in TOOL_LABELS]


def check_answer(answer: str, cited: list[str], claims: list[dict], evidence: str,
                 labels: dict[str, str], results: list[dict], question: str,
                 today: str) -> CodeChecks:
    """Deterministic checks: every citation must be an evidence label, every figure must have
    a source, and tool numbers must appear unchanged."""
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
    problems.extend(claim_problems(claims))
    # every amount, percentage and date must be in the evidence, a tool result or the
    # question (q01, Run 11: an invented "turnover >EUR 150M" threshold)
    sources = [evidence, question]
    ungrounded = find_ungrounded(answer, sources, tool_outputs(results), today)
    for label in figure_labels(ungrounded):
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
    return CodeChecks(problems, invalid, ungrounded)


def merge_verdict(verdict: Verdict | None, checks: CodeChecks, claims: list[dict],
                  labels: dict[str, str]) -> dict:
    """Join the model's verdict with the code checks. The answer is grounded only if both
    find nothing. `verdict` is None when the model's output was invalid twice."""
    llm_checked = verdict is not None  # invalid output twice: only the code checks ran
    verdict = verdict or Verdict(grounded=True)
    v = verdict.model_dump()
    v["llm_checked"] = llm_checked
    v["missing_evidence"] = blank_if_none(v["missing_evidence"])
    # a flagged claim written into missing_evidence ("3: ...", "flagged_claims") is an
    # unsupported claim (wording: repair), not missing evidence (replan)
    if claims and re.match(r"^\s*(?:\d+\s*[:.)]|flagged)", v["missing_evidence"], re.I):
        if not re.match(r"^\s*flagged\w*\s*$", v["missing_evidence"], re.I):
            v["unsupported_claims"].append(v["missing_evidence"])
        v["missing_evidence"] = ""
    if not labels:
        v["missing_evidence"] = "no evidence was retrieved; search for the question's legal basis"
    v["unsupported_claims"] = [c for c in v["unsupported_claims"] if blank_if_none(c)]
    v["invalid_citations"] = checks.invalid_citations
    v["ungrounded_figures"] = figure_labels(checks.ungrounded)
    v["code_problems"] = checks.problems
    v["unsupported_claims"] = v["unsupported_claims"] + checks.problems
    # the model's flags count even when it also says grounded=true
    v["grounded"] = (v["grounded"] and not v["unsupported_claims"]
                     and not v["missing_evidence"].strip())
    return v


def decide_action(grounded: bool, missing_evidence: str, rnd: int, max_revisions: int) -> str:
    """accept, give_up (revision budget spent), replan (evidence missing -> planner) or
    repair (wording -> synthesizer)."""
    if grounded:
        return "accept"
    if rnd >= max_revisions:
        return "give_up"
    return "replan" if missing_evidence.strip() else "repair"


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
