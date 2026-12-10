"""Maximum administrative fine under Art. 99 / 101 AI Act, as amended by the Omnibus.

Deterministic on purpose: "whichever is higher" (large undertakings) vs "whichever is
lower" (SMEs for all tiers; SMCs only for the Art. 99(4) and (5) tiers, per the new
Art. 99(6a)) is exactly the kind of rule a 9B model gets wrong.
"""

from __future__ import annotations

from typing import Literal

from langchain_core.tools import tool
from pydantic import BaseModel, Field

ViolationType = Literal[
    "prohibited_practice",  # Art. 5  -> Art. 99(3)
    "operator_obligation",  # Arts. 16, 22-24, 25(2),(4) [Omnibus], 26, 31-34, 50 -> Art. 99(4)
    "incorrect_information",  # Art. 99(5)
    "gpai_provider",  # Art. 101 (Commission fines on GPAI model providers)
]
CompanySize = Literal["large", "sme", "smc"]

TIERS: dict[str, dict] = {
    "prohibited_practice": {"fixed": 35_000_000, "pct": 0.07, "basis": "Art. 99(3) AI Act"},
    "operator_obligation": {"fixed": 15_000_000, "pct": 0.03, "basis": "Art. 99(4) AI Act"},
    "incorrect_information": {"fixed": 7_500_000, "pct": 0.01, "basis": "Art. 99(5) AI Act"},
    "gpai_provider": {"fixed": 15_000_000, "pct": 0.03, "basis": "Art. 101(1) AI Act"},
}


class FineInput(BaseModel):
    violation_type: ViolationType = Field(description="Which penalty tier the infringement falls in")
    annual_turnover_eur: float = Field(
        ge=0, allow_inf_nan=False,
        description="Total worldwide annual turnover for the preceding financial year, EUR")
    company_size: CompanySize = Field("large", description="large, sme or smc (small mid-cap)")


class FineResult(BaseModel):
    max_fine_eur: float
    rule: Literal["higher", "lower"]
    fixed_cap_eur: float
    turnover_cap_eur: float
    legal_basis: list[str]
    explanation: str


def eur(x: float) -> str:
    """'EUR 24,000,000' or 'EUR 1,234.56': cents only when there are any."""
    return f"EUR {x:,.0f}" if float(x).is_integer() else f"EUR {x:,.2f}"


def _relief_basis(violation_type: ViolationType, company_size: CompanySize) -> str | None:
    if violation_type == "gpai_provider":
        return None
    if company_size == "sme":
        return "Art. 99(6) AI Act (SMEs)"
    if company_size == "smc" and violation_type != "prohibited_practice":
        return "Art. 99(6a) AI Act, inserted by Omnibus Art. 1(38)"
    return None


def compute_fine(violation_type: ViolationType, annual_turnover_eur: float,
                 company_size: CompanySize = "large") -> FineResult:
    tier = TIERS[violation_type]
    fixed, pct_cap = tier["fixed"], round(tier["pct"] * annual_turnover_eur, 2)
    basis = [tier["basis"]]
    relief = _relief_basis(violation_type, company_size)
    if relief:
        basis.append(relief)
        amount, rule = min(fixed, pct_cap), "lower"
    else:
        amount, rule = max(fixed, pct_cap), "higher"
    note = ""
    if company_size == "smc" and violation_type == "prohibited_practice":
        note = " The Omnibus SMC relief (Art. 99(6a)) covers only paragraphs 4 and 5, not Art. 5 breaches."
    if violation_type == "gpai_provider" and company_size != "large":
        note = " Art. 101 has no SME/SMC reduction."
    factors = ("the Commission's assessment under Art. 101(1); the cap applies only where the "
               "Commission finds the provider intentionally or negligently infringed the "
               "provisions listed there" if violation_type == "gpai_provider"
               else "the Art. 99(7) factors")
    size_label = {"large": "a large undertaking", "sme": "an SME", "smc": "a small mid-cap (SMC)"}
    explanation = (
        f"For {size_label[company_size]} ({tier['basis']}): the cap is {eur(fixed)} or "
        f"{tier['pct']:.0%} of total worldwide annual turnover for the preceding financial "
        f"year ({eur(pct_cap)}), whichever is {rule}: maximum {eur(amount)}.{note} "
        f"This is an upper limit; the actual fine depends on {factors}."
    )
    return FineResult(max_fine_eur=amount, rule=rule, fixed_cap_eur=fixed,
                      turnover_cap_eur=pct_cap, legal_basis=basis, explanation=explanation)


TIER_SCOPE = {
    "prohibited_practice": "prohibited AI practices (Article 5)",
    "operator_obligation": ("obligations of providers, authorised representatives, importers, "
                            "distributors and deployers, notified bodies, and the transparency "
                            "obligations (e.g. Articles 16, 22-24, 26, 31-34, 50)"),
    "incorrect_information": ("supplying incorrect, incomplete or misleading information to "
                              "notified bodies or national competent authorities in reply to a request"),
    "gpai_provider": "providers of general-purpose AI models (Commission fines)",
}


def fine_tiers() -> dict:
    """All fine tiers with their exact caps: the answer for a fine question that does not
    give the breach, the turnover or the company size, instead of guessing a figure."""
    tiers = [{"violation_type": k, "fixed_cap_eur": t["fixed"], "turnover_pct": t["pct"] * 100,
              "legal_basis": t["basis"], "covers": TIER_SCOPE[k]} for k, t in TIERS.items()]
    lines = [f"{eur(t['fixed'])} or {t['pct']:.0%} of total worldwide annual turnover "
             f"({t['basis']}) for {TIER_SCOPE[k]}" for k, t in TIERS.items()]
    explanation = (
        "The maximum fine depends on the provision breached: " + "; ".join(lines) + ". "
        "For a large undertaking the higher of the two amounts applies. For an SME the lower "
        "amount applies in every Art. 99 tier, including prohibited practices (Art. 99(6)). "
        "For a small mid-cap (SMC) the lower amount applies only in the Art. 99(4) and 99(5) "
        "tiers, not for prohibited practices (Art. 99(6a), inserted by Omnibus Art. 1(38)). "
        "Art. 101 has no SME/SMC reduction. A figure needs the breach, the company size and the worldwide annual "
        "turnover; the actual fine within the cap depends on the Art. 99(7) factors.")
    return {"kind": "tiers", "tiers": tiers, "explanation": explanation}


@tool("fine_calculator", args_schema=FineInput)
def fine_calculator(violation_type: ViolationType, annual_turnover_eur: float,
                    company_size: CompanySize = "large") -> dict:
    """Compute the maximum AI Act administrative fine for an infringement type,
    worldwide turnover and company size (large / SME / SMC)."""
    return compute_fine(violation_type, annual_turnover_eur, company_size).model_dump()
