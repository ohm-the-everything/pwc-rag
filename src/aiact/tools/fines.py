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


def compute_fine(violation_type: ViolationType, annual_turnover_eur: float,
                 company_size: CompanySize = "large") -> FineResult:
    tier = TIERS[violation_type]
    fixed, pct_cap = tier["fixed"], round(tier["pct"] * annual_turnover_eur, 2)
    basis = [tier["basis"]]

    lower = False
    if violation_type != "gpai_provider":
        if company_size == "sme":
            lower, basis = True, basis + ["Art. 99(6) AI Act (SMEs)"]
        elif company_size == "smc" and violation_type != "prohibited_practice":
            lower, basis = True, basis + ["Art. 99(6a) AI Act, inserted by Omnibus Art. 1(38)"]

    amount = min(fixed, pct_cap) if lower else max(fixed, pct_cap)
    rule = "lower" if lower else "higher"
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


@tool("fine_calculator", args_schema=FineInput)
def fine_calculator(violation_type: ViolationType, annual_turnover_eur: float,
                    company_size: CompanySize = "large") -> dict:
    """Compute the maximum AI Act administrative fine for an infringement type,
    worldwide turnover and company size (large / SME / SMC)."""
    return compute_fine(violation_type, annual_turnover_eur, company_size).model_dump()
