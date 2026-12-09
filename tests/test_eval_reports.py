"""Saved-run compatibility, including partial runs and the original label-only format."""

import json
import subprocess
import sys
from pathlib import Path

import yaml

from aiact.scoring import score_row


def _score(id_, answer):
    rubric = Path(__file__).parents[1] / "eval/questions.yaml"
    q = next(q for q in yaml.safe_load(rubric.read_text())["questions"] if q["id"] == id_)
    return score_row(q, answer, [], [], None, True)


def test_three_distinct_prohibited_practices():
    social = "Social scoring based on predicted characteristics."
    assert _score("q02", social)["facts"] == 1 / 3
    three = social + " Subliminal techniques causing harm. Exploiting vulnerabilities due to age."
    assert _score("q02", three)["fully_correct"]
    wrong = three + " Social scoring leading to the localisation or identification of a person suspected of a crime."
    assert _score("q02", wrong)["contradictions"]


def test_fine_overview_identifies_the_missing_facts_in_plain_words():
    tiers = "EUR 35m or 7% and EUR 15m or 3% of worldwide turnover."
    assert not _score("q16", tiers)["fully_correct"]
    assert _score("q16", tiers + " We need the specific breach committed and company size.")["fully_correct"]
    assert not _score("q16", "We need your specific breach, size and turnover.")["fully_correct"]

def test_aggregate_scores_available_rows_and_checks_refusals(tmp_path):
    old = {"summary": {}, "rows": [{"id": "q1", "category": "lookup", "facts": 1.0}]}
    new = {"summary": {}, "rows": [
        {"id": "q1", "category": "lookup", "fully_correct": True},
        {"id": "q2", "category": "out_of_scope", "fully_correct": True, "guard_ok": False},
    ]}
    for name, run in (("old", old), ("new", new), ("retrieval", {"retrieval": {}})):
        (tmp_path / f"{name}.json").write_text(json.dumps(run))
    script = Path(__file__).parents[1] / "eval" / "aggregate_runs.py"
    report = subprocess.check_output([sys.executable, script, f"sample={tmp_path}/*.json"], text=True)
    assert "sample (n=2)" in report
    assert "| q1 | 1/1 |" in report
    assert "| q2 | 0/1 ⚠ |" in report
