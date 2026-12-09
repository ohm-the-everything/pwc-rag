"""Saved-run compatibility, including partial runs and the original label-only format."""

import json
import subprocess
import sys
from pathlib import Path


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
