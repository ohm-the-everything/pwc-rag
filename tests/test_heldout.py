"""Offline checks for the report-only rubric and question-file selection."""

import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

import pytest

from aiact.ingest.parse import load_corpus
from aiact.scoring import ref_match
from aiact.tools.deadlines import DeadlineInput
from aiact.tools.fines import FineInput

ROOT = Path(__file__).resolve().parents[1]
HELDOUT = ROOT / "eval/heldout.yaml"


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.syspath_prepend(str(HELDOUT.parent))
    import run_eval

    return run_eval


def test_heldout_rubric(runner):
    as_of, qs = runner.load(HELDOUT)
    dev_date, dev = runner.load()
    assert as_of == dev_date == "2026-12-08"
    assert [q["id"] for q in qs] == [f"h{i:02}" for i in range(1, 51)]
    labels = {chunk.citation for chunk in load_corpus(ROOT / "data/raw")}
    required = {"id", "category", "question", "in_scope", "expected_refs", "facts", "tools"}
    schemas = {"fine_calculator": FineInput, "deadline_calculator": DeadlineInput}
    for q in qs:
        assert required <= q.keys() <= required | {"forbidden", "min_fact_groups"}, q["id"]
        assert q["category"] in {d["category"] for d in dev}
        assert isinstance(q["question"], str) and q["question"].strip()
        assert q["in_scope"] is (q["category"] != "out_of_scope")
        for field in ("expected_refs", "facts", "tools"):
            assert isinstance(q[field], list)
        assert bool(q["expected_refs"]) == bool(q["facts"]) == q["in_scope"]
        for ref in q["expected_refs"]:
            assert any(ref_match(ref, label) for label in labels), (q["id"], ref)
        if "min_fact_groups" in q:
            assert 1 <= q["min_fact_groups"] <= len(q["facts"])
        for group in q["facts"]:
            assert isinstance(group, list) and group
            for fact in group:
                assert isinstance(fact, str) and fact.strip()
                if fact.startswith("re:"):
                    re.compile(fact[3:], re.I)
                elif fact.startswith("date:"):
                    date.fromisoformat(fact[5:])
                elif fact.startswith("eur:"):
                    assert float(fact[4:]) >= 0
        for pattern in q.get("forbidden", []):
            re.compile(pattern, re.I)
        for call in q["tools"]:
            assert q["in_scope"]
            schema = schemas[call["tool"]]
            args = {k: v for k, v in call.items() if k != "tool"}
            if schema is FineInput and not args:
                assert q["category"] == "missing_facts"  # planner's tier overview
            else:
                assert args.keys() <= schema.model_fields.keys()
                schema.model_validate(args)


@pytest.mark.parametrize("mode", ["agent", "baseline"])
def test_question_selection_and_rescore(runner, monkeypatch, tmp_path, mode):
    # Exercise CLI plumbing with one synthetic saved refusal. No model or store.
    async def fake_run(as_of, qs):
        assert [q["id"] for q in qs] == ["h47"]
        return [{"id": "h47", "category": "out_of_scope", "in_scope": False, "guard_ok": True,
                 "latency_s": 0.1, "llm_calls": 0, "answer": "Outside scope.", "citations": []}]

    monkeypatch.setattr(runner, "OUT", tmp_path)
    monkeypatch.setattr(runner, f"run_{mode}", fake_run)
    monkeypatch.setattr(runner, "provenance", lambda started: {})
    monkeypatch.setattr(sys, "argv", ["run_eval", mode, "--questions", str(HELDOUT),
                                     "--only", "h47", "--tag", "test"])
    runner.main()
    path = tmp_path / f"{mode}-heldout-test.json"
    meta = json.loads(path.read_text())["meta"]
    assert meta["questions_file"] == "heldout.yaml"
    assert meta["questions_sha256"] == hashlib.sha256(HELDOUT.read_bytes()).hexdigest()

    runner.rescore([str(path)])
    result = json.loads(path.with_suffix(".rescored.json").read_text())
    assert result["meta"]["rescore_questions"] == {k: meta[k] for k in ("questions_file", "questions_sha256")}
    assert result["rows"][0]["fully_correct"]

    # Explicit selection also works for an untagged result without provenance.
    legacy = tmp_path / "imported.json"
    legacy.write_text(json.dumps({"rows": result["rows"]}))
    monkeypatch.setattr(sys, "argv", ["run_eval", "rescore", "--questions", str(HELDOUT), str(legacy)])
    runner.main()
    assert (tmp_path / "imported-heldout.rescored.json").is_file()
