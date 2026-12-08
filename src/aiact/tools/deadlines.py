"""When does an AI Act obligation apply? Art. 113 / 111 as amended by the Omnibus.

The Omnibus (Reg. 2026/1744, in force 27 July 2026) moved several dates. A model's
training data predates it, so dates come from this table, never from the LLM.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from langchain_core.tools import tool
from pydantic import BaseModel, Field

Obligation = Literal[
    "ai_literacy",
    "prohibited_practices",
    "prohibited_intimate_imagery_csam",
    "gpai_models",
    "gpai_models_legacy",
    "gpai_fines",
    "governance_and_penalties",
    "notified_bodies",
    "transparency",
    "transparency_watermarking_legacy",
    "high_risk_annex_iii",
    "high_risk_annex_i",
    "high_risk_legacy_public_authorities",
    "large_scale_it_systems",
    "general_application",
]

# Caveats the answer must carry for legacy (already-on-the-market) systems.
NOTES: dict[str, str] = {
    "high_risk_annex_iii": (
        "Systems placed on the market before this date are covered only if significantly "
        "changed in design afterwards (Art. 111(2)); legacy systems used by public "
        "authorities must comply by 2 August 2030. Art. 6(5) is excluded from the deferral."),
    "high_risk_annex_i": (
        "Same legacy rule as Annex III systems (Art. 111(2), significant design change)."),
    "large_scale_it_systems": (
        "Applies to AI components of Annex X systems placed on the market before 2 August 2027."),
    "gpai_models_legacy": "A compliance deadline for existing models, not an application date.",
    "transparency_watermarking_legacy": (
        "A compliance deadline for systems already on the market, not an application date."),
}

# obligation -> (applies_from, original date if the Omnibus changed it, description, basis)
SCHEDULE: dict[str, tuple[date, date | None, str, str]] = {
    "ai_literacy": (date(2025, 2, 2), None,
                    "AI literacy (Art. 4; replaced by Omnibus Art. 1(5))",
                    "Art. 113(a) AI Act"),
    "prohibited_practices": (date(2025, 2, 2), None, "Prohibited AI practices (Art. 5(1)(a)-(h))",
                             "Art. 113(a) AI Act"),
    "prohibited_intimate_imagery_csam": (
        date(2026, 12, 2), None,
        "New prohibitions on non-consensual intimate imagery and CSAM (Art. 5(1)(ba),(bb))",
        "Art. 113(a) as amended by Omnibus Art. 1(40)"),
    "gpai_models": (date(2025, 8, 2), None, "Obligations for general-purpose AI model providers (Chapter V)",
                    "Art. 113(b) AI Act"),
    "gpai_models_legacy": (date(2027, 8, 2), None,
                           "GPAI models placed on the market before 2 Aug 2025",
                           "Art. 111(3) AI Act"),
    "gpai_fines": (date(2026, 8, 2), None, "Commission fines on GPAI providers (Art. 101)",
                   "Art. 113 (general date; Art. 101 excluded from point (b))"),
    "governance_and_penalties": (date(2025, 8, 2), None,
                                 "Governance (Chapter VII) and penalties (Chapter XII)",
                                 "Art. 113(b) AI Act"),
    "notified_bodies": (date(2025, 8, 2), None, "Notifying authorities and notified bodies (Chapter III Section 4)",
                        "Art. 113(b) AI Act"),
    "transparency": (date(2026, 8, 2), None, "Transparency obligations (Art. 50)",
                     "Art. 113 AI Act (general date of application)"),
    "transparency_watermarking_legacy": (
        date(2026, 12, 2), None,
        "Art. 50(2) marking of synthetic content for generative systems placed on the market before 2 Aug 2026",
        "Art. 111(4), inserted by Omnibus Art. 1(39)"),
    "high_risk_annex_iii": (date(2027, 12, 2), date(2026, 8, 2),
                            "High-risk AI systems under Art. 6(2) and Annex III (stand-alone)",
                            "Art. 113(c)(i) as amended by Omnibus Art. 1(40)"),
    "high_risk_annex_i": (date(2028, 8, 2), date(2027, 8, 2),
                          "High-risk AI systems under Art. 6(1) and Annex I (product safety components)",
                          "Art. 113(c)(ii) as amended by Omnibus Art. 1(40)"),
    "high_risk_legacy_public_authorities": (
        date(2030, 8, 2), None,
        "Legacy high-risk systems used by public authorities",
        "Art. 111(2) AI Act (as replaced by Omnibus Art. 1(39))"),
    "large_scale_it_systems": (date(2030, 12, 31), None,
                               "AI components of large-scale EU IT systems (Annex X)",
                               "Art. 111(1) AI Act"),
    "general_application": (date(2026, 8, 2), None, "General date of application of the AI Act",
                            "Art. 113 AI Act"),
}


class DeadlineInput(BaseModel):
    obligation: Obligation = Field(description="Which obligation or system category")
    reference_date: date | None = Field(
        None, description="Date for the 'days remaining' countdown only (default: today). "
                          "Dates always reflect the law as amended by the Omnibus.")


@tool("deadline_calculator", args_schema=DeadlineInput)
def deadline_calculator(obligation: Obligation, reference_date: date | None = None) -> dict:
    """Return the date from which an AI Act obligation applies (taking the 2026 Digital
    Omnibus amendments into account), whether it already applies and how many days remain."""
    return compute_deadline(obligation, reference_date)


def compute_deadline(obligation: Obligation, reference_date: date | None = None) -> dict:
    applies_from, original, what, basis = SCHEDULE[obligation]
    ref = reference_date or date.today()
    days = (applies_from - ref).days
    status = "already applies" if days <= 0 else f"applies in {days} days"
    changed = (f" The Omnibus postponed this from {original:%-d %B %Y}." if original else "")
    return {
        "obligation": obligation,
        "description": what,
        "applies_from": applies_from.isoformat(),
        "original_date": original.isoformat() if original else None,
        "changed_by_omnibus": original is not None,
        "reference_date": ref.isoformat(),
        "days_remaining": max(days, 0),
        "status": status,
        "legal_basis": basis,
        "note": NOTES.get(obligation),
        "explanation": f"{what}: applies from {applies_from:%-d %B %Y} ({status} as of "
                       f"{ref:%-d %B %Y}).{changed} Basis: {basis}."
                       + (f" Note: {NOTES[obligation]}" if obligation in NOTES else ""),
    }
