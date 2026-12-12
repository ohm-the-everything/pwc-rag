"""Answer scoring shared by the evaluation (eval/run_eval.py) and the UI test bench.

A question/scenario dict has: in_scope, expected_refs, tools (expected calls with the
arguments that matter), facts (any-of groups; "date:", "eur:", "re:" prefixes), and an
optional `forbidden` list of regexes. See eval/questions.yaml.
"""

from __future__ import annotations

import re

from aiact.evidence import TOOL_LABELS, answer_body, build_evidence, citation_valid
from aiact.grounding import (
    cap_pairs,
    match_text,
    mentions_amount,
    mentions_date,
    tier_misattributions,
    ungrounded_figures,
)

# Statutory caps: amount -> percentage (Art. 99(3)-(5), Art. 101(1)).
STATUTORY_CAPS = {35_000_000.0: 7.0, 15_000_000.0: 3.0, 7_500_000.0: 1.0}


def ref_match(expected: str, citation: str) -> bool:
    """'AI Act Article 6' matches 'AI Act Article 6' but not 'AI Act Article 60';
    'Omnibus Art. 1(38)' matches 'Omnibus Art. 1(38) → Article 99'."""
    return citation == expected or citation.startswith((expected + "(", expected + " "))


def fact_ok(fact: str, answer: str) -> bool:
    if fact.startswith("date:"):
        return mentions_date(answer, fact[5:])
    if fact.startswith("eur:"):
        return mentions_amount(answer, float(fact[4:]))
    answer = match_text(answer)
    if fact.startswith("re:"):
        return re.search(fact[3:], answer, re.I) is not None
    return fact.lower() in answer.lower()


def facts_score(groups: list[list[str]], answer: str,
                minimum: int | None = None) -> tuple[float, list[str]]:
    if not groups:
        return 1.0, []
    missed = [" | ".join(g) for g in groups if not any(fact_ok(f, answer) for f in g)]
    if minimum is None:
        return 1 - len(missed) / len(groups), missed
    if not 1 <= minimum <= len(groups):
        raise ValueError("the required number of facts must be between one and the number of groups")
    matched = len(groups) - len(missed)
    if matched >= minimum:
        return 1.0, []
    return matched / minimum, [f"{minimum - matched} more distinct example(s) needed"]


def contradictions(q: dict, answer: str) -> list[str]:
    out = [f"cap EUR {a:,.0f} or {p:g}% (statute: {STATUTORY_CAPS[a]:g}%)"
           for a, p in sorted(cap_pairs(answer))
           if a in STATUTORY_CAPS and p != STATUTORY_CAPS[a]]
    answer = match_text(answer)
    out += [f"forbidden: {pat}" for pat in q.get("forbidden", [])
            if re.search(pat, answer, re.I)]
    return out


def ref_recall(expected: list[str], citations: list[str]) -> float | None:
    if not expected:
        return None
    return sum(any(ref_match(e, c) for c in citations) for e in expected) / len(expected)


def planned_tool_calls(trace: list[dict]) -> list[dict]:
    """Tool steps the planner produced (all rounds), with the arguments it chose."""
    calls = []
    for ev in trace:
        if ev.get("node") == "planner":
            for st in (ev.get("detail") or {}).get("subtasks", []):
                if st.get("kind") in ("fine", "deadline"):
                    calls.append(st)
    return calls


def _arg_equal(key: str, got, want) -> bool:
    # turnover is a float from JSON: equal to the euro (gold values are whole euros)
    if key == "annual_turnover_eur":
        return got is not None and abs(float(got) - float(want)) < 1
    return got == want


def tool_scores(expected: list[dict], trace: list[dict]) -> dict:
    """Tool selection (by tool) and argument exactness (every expected argument equal to
    what the planner passed), from the planner's own trace."""
    called = planned_tool_calls(trace)
    got = [TOOL_LABELS[c["kind"]] for c in called]
    exp = [t["tool"] for t in expected]
    tp = sum(min(exp.count(n), got.count(n)) for n in set(exp))
    # one-to-one: each planned call can satisfy at most one expected call
    unused = list(called)
    args_ok = []
    for t in expected:
        want = {k: v for k, v in t.items() if k != "tool"}
        hit = next((c for c in unused if TOOL_LABELS[c["kind"]] == t["tool"]
                    and all(_arg_equal(k, c.get(k), v) for k, v in want.items())), None)
        if hit is not None:
            unused.remove(hit)
        args_ok.append(hit is not None)
    return {"tp": tp, "n_called": len(got), "n_expected": len(exp),
            "args_ok": sum(args_ok), "args_n": len(args_ok)}


def verifier_path(trace: list[dict]) -> list[str]:
    return [(ev.get("detail") or {}).get("action") for ev in trace if ev.get("node") == "verifier"]


def grounding(q: dict, body: str, results: list[dict] | None, as_of: str,
              evidence: str | None = None) -> list[str] | None:
    """Figures in the answer found in no evidence passage, tool result or the question.
    None when the evidence text was not saved (runs before Run 11)."""
    # every result must carry its output (older runs saved only labels)
    if not results or not all(r.get("output") or r.get("error") for r in results):
        return None
    if evidence is None:
        evidence, _ = build_evidence(results)
    tools = [r.get("output") or {} for r in results if r["kind"] in TOOL_LABELS]
    return ungrounded_figures(body, [evidence, q["question"]], tools, as_of)


def score_row(q: dict, answer: str, citations: list[str], trace: list[dict],
              labels, in_scope: bool | None, results: list[dict] | None = None,
              as_of: str = "", *, evidence: str | None = None) -> dict:
    """Metrics that can be recomputed from a saved row (used by run and rescore)."""
    body = answer_body(answer)
    fscore, missed = facts_score(q["facts"], body, q.get("min_fact_groups"))
    path = verifier_path(trace)
    invalid = ([c for c in citations if not citation_valid(c, labels)]
               if labels is not None else None)
    if q["in_scope"]:
        contra = contradictions(q, body)
        correct = fscore == 1.0 and not contra
        figures = grounding(q, body, results, as_of, evidence)
        tiers = tier_misattributions(body)
        tools = tool_scores(q["tools"], trace) if trace else None
    else:
        contra, figures, tiers = [], [], []
        correct = in_scope is False
        tools = None
    return {
        **({"stratum": q["stratum"]} if "stratum" in q else {}),
        "guard_ok": in_scope == q["in_scope"],
        "facts": fscore, "missed_facts": missed, "contradictions": contra,
        "fully_correct": correct,
        "citation_recall": ref_recall(q["expected_refs"], citations),
        "invalid_citations": invalid,
        "ungrounded_figures": figures, "tier_misattributions": tiers,
        "verifier_path": path,
        "first_pass_accept": (path[0] == "accept") if path else None,
        "tools": tools,
    }
