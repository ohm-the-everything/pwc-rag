from datetime import date

import pytest
from pydantic import ValidationError

from aiact.tools.deadlines import compute_deadline, deadline_calculator
from aiact.tools.fines import compute_fine, fine_calculator


@pytest.mark.parametrize("vt,turnover,size,expected", [
    ("operator_obligation", 2e9, "large", 60_000_000),      # 3% > 15m -> higher
    ("operator_obligation", 1e8, "large", 15_000_000),      # 3% = 3m < 15m -> fixed
    ("prohibited_practice", 4e7, "sme", 2_800_000),         # SME: lower of 35m / 7%
    ("operator_obligation", 8e8, "smc", 15_000_000),        # SMC (Omnibus 99(6a)): lower
    ("prohibited_practice", 2e8, "smc", 35_000_000),        # SMC relief not for Art. 5
    ("incorrect_information", 1e9, "large", 10_000_000),    # 1% = 10m > 7.5m
    ("gpai_provider", 1e10, "large", 300_000_000),          # Art. 101
    ("gpai_provider", 1e8, "sme", 15_000_000),              # Art. 101: no SME relief
])
def test_fines(vt, turnover, size, expected):
    assert compute_fine(vt, turnover, size).max_fine_eur == expected


def test_fine_tool_rejects_bad_input():
    with pytest.raises(ValidationError):
        fine_calculator.invoke({"violation_type": "operator_obligation",
                                "annual_turnover_eur": float("inf")})


def test_omnibus_postponed_high_risk_dates():
    d = compute_deadline("high_risk_annex_iii", date(2026, 12, 8))
    assert d["applies_from"] == "2027-12-02" and d["original_date"] == "2026-08-02"
    assert d["days_remaining"] == 359 and d["changed_by_omnibus"]
    assert compute_deadline("high_risk_annex_i")["applies_from"] == "2028-08-02"


def test_already_applicable():
    d = deadline_calculator.invoke({"obligation": "prohibited_practices",
                                    "reference_date": "2026-12-08"})
    assert d["status"] == "already applies" and d["days_remaining"] == 0


def test_deadline_kinds_use_the_right_verb():
    legacy = compute_deadline("transparency_watermarking_legacy", date(2026, 12, 8))
    assert "must comply by 2 December 2026" in legacy["explanation"]
    assert legacy["kind"] == "compliance_deadline"
    hr = compute_deadline("high_risk_annex_iii", date(2026, 12, 8))
    assert "except Art. 6(5)" in hr["note"] and "applies from 2 December 2027" in hr["explanation"]
