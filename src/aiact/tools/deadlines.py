"""When does an AI Act obligation apply? Art. 113 / 111 as amended by the Omnibus.

The Omnibus (Reg. 2026/1744, in force 27 July 2026) moved several dates. A model's
training data predates it, so dates come from this table, never from the LLM.

Two kinds of date are distinguished: an *application date* (Art. 113: the rules apply
from that day) and a *compliance deadline* (Art. 111: existing systems must comply by
that day). The explanation wording follows the kind.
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
    "sectoral_amendments",
    "transparency",
    "transparency_watermarking_legacy",
    "high_risk_annex_iii",
    "high_risk_annex_i",
    "high_risk_legacy_public_authorities",
    "large_scale_it_systems",
    "general_application",
]

# Caveats the answer must carry.
NOTES: dict[str, str] = {
    "high_risk_annex_iii": (
        "The deferred date covers Chapter III Sections 1-3 except Art. 6(5). High-risk systems "
        "placed on the market or put into service before this date are covered only if "
        "significantly changed in design afterwards (Art. 111(2)); providers and deployers of "
        "such systems intended to be used by public authorities must comply by 2 August 2030."),
    "high_risk_annex_i": (
        "The deferred date covers Chapter III Sections 1-3 except Art. 6(5). The same legacy "
        "rule applies as for Annex III systems (Art. 111(2), significant design change). "
        "Machinery (Regulation 2023/1230) moved to Annex I Section B under Omnibus Art. 1(41). "
        "For Section B products, Art. 2(2) as amended by Omnibus Art. 1(2) limits application "
        "to Art. 6(1), Art. 60a and Arts. 102 to 112. Arts. 57, 58 and 59 apply only insofar "
        "as the sectoral legislation incorporates the high-risk AI requirements."),
    "large_scale_it_systems": (
        "AI components of Annex X systems placed on the market or put into service before "
        "2 August 2027 must be brought into compliance by this date."),
    "gpai_models_legacy": "Providers of these existing models must comply by this date.",
    "transparency_watermarking_legacy": (
        "Providers of these existing generative systems must comply with Art. 50(2) by this date."),
    "ai_literacy": (
        "Art. 4 applied from this date; the Omnibus (Art. 1(5)) replaced its wording from "
        "27 July 2026, turning it into an obligation to support AI literacy measures."),
    "governance_and_penalties": (
        "Chapter XII applies from this date except Art. 101 (Commission fines on GPAI "
        "providers), which applies from 2 August 2026."),
}

# obligation -> (date, original date if the Omnibus changed it, description, basis, kind)
# kind: "applies" = application date (Art. 113); "deadline" = compliance deadline (Art. 111)
SCHEDULE: dict[str, tuple[date, date | None, str, str, str]] = {
    "ai_literacy": (date(2025, 2, 2), None, "AI literacy (Art. 4)", "Art. 113(a) AI Act",
                    "applies"),
    "prohibited_practices": (date(2025, 2, 2), None, "Prohibited AI practices (Art. 5(1)(a)-(h))",
                             "Art. 113(a) AI Act", "applies"),
    "prohibited_intimate_imagery_csam": (
        date(2026, 12, 2), None,
        "New prohibitions on non-consensual intimate imagery and CSAM (Art. 5(1)(ba),(bb), "
        "Art. 5(1a),(1b))",
        "Art. 113(a) as amended by Omnibus Art. 1(40)", "applies"),
    "gpai_models": (date(2025, 8, 2), None,
                    "Obligations for general-purpose AI model providers (Chapter V)",
                    "Art. 113(b) AI Act", "applies"),
    "gpai_models_legacy": (date(2027, 8, 2), None,
                           "GPAI models placed on the market before 2 August 2025",
                           "Art. 111(3) AI Act", "deadline"),
    "gpai_fines": (date(2026, 8, 2), None, "Commission fines on GPAI providers (Art. 101)",
                   "Art. 113 (general date; Art. 101 is excepted from point (b))", "applies"),
    "governance_and_penalties": (date(2025, 8, 2), None,
                                 "Governance (Chapter VII) and penalties (Chapter XII, except Art. 101)",
                                 "Art. 113(b) AI Act", "applies"),
    # Omnibus Art. 1(40)(c): "Articles 102 to 110 shall apply from 27 July 2026."
    "sectoral_amendments": (date(2026, 7, 27), date(2026, 8, 2),
                            "Amendments to sectoral Union legislation (Articles 102 to 110)",
                            "Art. 113(d), added by Omnibus Art. 1(40)(c)", "applies"),
    "notified_bodies": (date(2025, 8, 2), None,
                        "Notifying authorities and notified bodies (Chapter III Section 4)",
                        "Art. 113(b) AI Act", "applies"),
    "transparency": (date(2026, 8, 2), None, "Transparency obligations (Art. 50)",
                     "Art. 113 AI Act (general date of application)", "applies"),
    "transparency_watermarking_legacy": (
        date(2026, 12, 2), None,
        "Art. 50(2) marking of synthetic content by generative systems placed on the market "
        "before 2 August 2026",
        "Art. 111(4), added by Omnibus Art. 1(39)", "deadline"),
    "high_risk_annex_iii": (date(2027, 12, 2), date(2026, 8, 2),
                            "High-risk rules (Chapter III Sections 1-3) for AI systems classified "
                            "under Art. 6(2) and Annex III",
                            "Art. 113(c)(i) as amended by Omnibus Art. 1(40)", "applies"),
    "high_risk_annex_i": (date(2028, 8, 2), date(2027, 8, 2),
                          "High-risk rules (Chapter III Sections 1-3) for AI systems classified "
                          "under Art. 6(1) and Annex I (product safety components)",
                          "Art. 113(c)(ii) as amended by Omnibus Art. 1(40)", "applies"),
    "high_risk_legacy_public_authorities": (
        date(2030, 8, 2), None,
        "Existing high-risk AI systems intended to be used by public authorities",
        "Art. 111(2) AI Act (as replaced by Omnibus Art. 1(39))", "deadline"),
    "large_scale_it_systems": (date(2030, 12, 31), None,
                               "AI components of large-scale EU IT systems (Annex X)",
                               "Art. 111(1) AI Act", "deadline"),
    "general_application": (date(2026, 8, 2), None, "General date of application of the AI Act",
                            "Art. 113 AI Act", "applies"),
}


def _day(d) -> str:
    """'2 August 2026'. (strftime's %-d is not portable: Windows rejects it.)"""
    return f"{d.day} {d:%B %Y}"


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


def _deadline_status(kind: str, days: int) -> tuple[str, str, str]:
    remaining = "1 day" if days == 1 else f"{days} days"
    if kind == "applies":
        status = "already applies" if days <= 0 else f"applies in {remaining}"
        return "application_date", "applies from", status
    status = "deadline passed" if days < 0 else f"{remaining} left to comply"
    return "compliance_deadline", "must comply by", status


def compute_deadline(obligation: Obligation, reference_date: date | None = None) -> dict:
    when, original, what, basis, kind = SCHEDULE[obligation]
    ref = reference_date or date.today()
    days = (when - ref).days
    date_kind, verb, status = _deadline_status(kind, days)
    changed = (f" The Omnibus {'postponed' if when > original else 'advanced'} this from {_day(original)}." if original else "")
    note = NOTES.get(obligation)
    return {
        "obligation": obligation,
        "description": what,
        "kind": date_kind,
        "applies_from": when.isoformat(),
        "original_date": original.isoformat() if original else None,
        "changed_by_omnibus": original is not None,
        "reference_date": ref.isoformat(),
        "days_remaining": max(days, 0),
        "status": status,
        "legal_basis": basis,
        "note": note,
        "explanation": f"{what}: {verb} {_day(when)} ({status} as of {_day(ref)})."
                       f"{changed} Basis: {basis}." + (f" Note: {note}" if note else ""),
    }
