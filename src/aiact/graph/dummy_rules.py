"""Deterministic stand-ins for each LLM decision (LLM_BACKEND=dummy).

They let the whole graph, the API, the UI, Docker and the tests run with no model.
The rules are deliberately simple keyword heuristics."""

from __future__ import annotations

import re

from pydantic import BaseModel

from aiact.graph.state import (
    DeadlineStep,
    FineStep,
    Grades,
    GuardDecision,
    Plan,
    Rewrite,
    SearchStep,
    Verdict,
)

_SCOPE = re.compile(
    r"\b(ai|artificial intelligence|ai act|omnibus|high[- ]risk|gpai|general[- ]purpose|"
    r"provider|deployer|prohibited|fine|penalt|annex|article|conformity|transparency|"
    r"deepfake|biometric|literacy|chatbot|model)\b", re.I)

_DEADLINE = [
    (r"intimate|csam|child sexual|nudif", "prohibited_intimate_imagery_csam"),
    (r"literacy", "ai_literacy"),
    (r"prohibit", "prohibited_practices"),
    (r"(gpai|general[- ]purpose).*(20(1\d|2[0-4])|placed on the market before|already on the market)",
     "gpai_models_legacy"),
    (r"gpai|general[- ]purpose", "gpai_models"),
    (r"watermark|synthetic|mark", "transparency_watermarking_legacy"),
    (r"transparen|chatbot|deepfake", "transparency"),
    (r"annex i\b|safety component|medical device|machinery", "high_risk_annex_i"),
    (r"high[- ]risk|annex iii|recruit|cv|credit|employment", "high_risk_annex_iii"),
]

_VIOLATION = [
    (r"prohibit|social scor|manipulat", "prohibited_practice"),
    (r"incorrect|misleading|false information", "incorrect_information"),
    (r"gpai|general[- ]purpose", "gpai_provider"),
]


def _first(rules, text, default=None):
    return next((v for pat, v in rules if re.search(pat, text, re.I)), default)


def respond(schema: type[BaseModel], ctx: dict, user: str) -> BaseModel:
    from aiact.graph.main_graph import parse_turnover

    q = ctx.get("question") or ctx.get("query") or user
    if schema is GuardDecision:
        ok = bool(_SCOPE.search(q))
        return GuardDecision(in_scope=ok)
    if schema is Plan:
        subtasks: list = [SearchStep(kind="search", query=q)]
        if re.search(r"fine|penalt|how much", q, re.I) and (t := parse_turnover(q)):
            # SMC first: "small mid-cap" must not match the SME rule's "small"
            size = "smc" if re.search(r"\bsmc\b|mid-?cap", q, re.I) else (
                "sme" if re.search(r"\bsme\b|start-?up|small", q, re.I) else "large")
            subtasks.append(FineStep(kind="fine",
                                     violation_type=_first(_VIOLATION, q, "operator_obligation"),
                                     annual_turnover_eur=t, company_size=size))
        when = re.search(r"when|deadline|from what date|apply from|by when|until", q, re.I)
        if when and (ob := _first(_DEADLINE, q)):
            subtasks.append(DeadlineStep(kind="deadline", obligation=ob))
        return Plan(subtasks=subtasks)
    if schema is Grades:
        passages = ctx.get("passages", [])
        return Grades(relevant=[i + 1 for i, p in enumerate(passages)
                                if (p.get("rerank_score") or 0) > 0 or i < 2])
    if schema is Rewrite:
        return Rewrite(query=f"{q} AI Act obligations")
    if schema is Verdict:
        return Verdict(grounded=True)
    raise ValueError(f"no dummy rule for {schema.__name__}")


def compose_answer(ctx: dict) -> str:
    """Template answer: tool explanations, then the opening of each evidence block."""
    lines = []
    for r in ctx.get("results", []):
        out = r.get("output", {})
        if r["kind"] == "fine" and out:
            lines.append(f"- {out['explanation']} [fine_calculator]")
        elif r["kind"] == "deadline" and out:
            lines.append(f"- {out['explanation']} [deadline_calculator]")
        elif r["kind"] == "search":
            for p in out.get("passages", [])[:2] + out.get("amendments", [])[:1]:
                snippet = p["text"][:220].replace("\n", " ")
                lines.append(f"- {snippet}… [{p['citation']}]")
    return "(dummy LLM) Relevant provisions:\n" + "\n".join(lines or ["- no evidence found"])
