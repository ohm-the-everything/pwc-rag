"""Offline checks for the report-only rubric and question-file selection."""

import hashlib
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from aiact.ingest.parse import load_corpus
from aiact.scoring import contradictions, facts_score, ref_match
from aiact.tools.deadlines import DeadlineInput
from aiact.tools.fines import FineInput, fine_calculator

ROOT = Path(__file__).resolve().parents[1]
HELDOUT = ROOT / "eval/heldout.yaml"
EXTERNAL = ROOT / "eval/external.yaml"


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.syspath_prepend(str(HELDOUT.parent))
    import run_eval

    return run_eval


@pytest.mark.parametrize(("path", "prefix", "count"), [(HELDOUT, "h", 52), (EXTERNAL, "x", 20)])
def test_report_only_rubric(runner, path, prefix, count):
    as_of, qs = runner.load(path)
    dev_date, dev = runner.load()
    assert as_of == dev_date == "2026-12-08"
    assert [q["id"] for q in qs] == [f"{prefix}{i:02}" for i in range(1, count + 1)]
    labels = {chunk.citation for chunk in load_corpus(ROOT / "data/raw")}
    required = {"id", "category", "question", "in_scope", "expected_refs", "facts", "tools"}
    if path == EXTERNAL:
        required.update({"original_id", "source_url", "licence"})
    schemas = {"fine_calculator": FineInput, "deadline_calculator": DeadlineInput}
    for q in qs:
        assert required <= q.keys() <= required | {"forbidden", "min_fact_groups", "stratum"}, q["id"]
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


def test_external_provenance(runner):
    _, qs = runner.load(EXTERNAL)
    pinned = ("https://github.com/davidath/ai-act-evaluation-benchmark/"
              "blob/d323167f5597dfd9365b376c9afe7b0e414eb81a/qa_pairs.json")
    assert all(q["source_url"] == pinned and q["licence"] == "CC-BY-4.0" for q in qs)
    assert len({q["original_id"] for q in qs}) == len(qs)
    # Hash of the selected JSON pointers and verbatim strings from the pinned upstream file.
    # Keep upstream punctuation and non-breaking spaces intact, even in offline CI.
    wording = "".join(f"{q['original_id']}\t{q['question']}\n" for q in qs)
    upstream_hash = "f7c69217c5570c2d95a6072d8d7194fd0f7e2f667c8f3688159f4f7219edb3e6"
    assert hashlib.sha256(wording.encode()).hexdigest() == upstream_hash


@pytest.mark.parametrize(("qid", "tier", "rule", "amount"), [
    ("h51", "operator_obligation", "lower", 2_400_000),
    ("h52", "prohibited_practice", "higher", 35_000_000),
])
def test_smc_fine_keys(runner, qid, tier, rule, amount):
    q = next(q for q in runner.load(HELDOUT)[1] if q["id"] == qid)
    args = {"violation_type": tier, "company_size": "smc", "annual_turnover_eur": 80_000_000}
    assert q["tools"] == [{"tool": "fine_calculator", **args}]
    result = fine_calculator.invoke(args)
    assert (result["rule"], result["max_fine_eur"]) == (rule, amount)
    assert facts_score(q["facts"], result["explanation"]) == (1, [])
    assert not contradictions(q, result["explanation"])
    if qid == "h52":
        assert contradictions(q, "As an SMC, you should take the lower of €35m and 7%.")
        assert contradictions(q, "The lower cap applies here.")
        assert not contradictions(q, "SMEs use the lower cap. For this SMC, the higher cap applies.")


@pytest.mark.parametrize("mode", ["agent", "baseline"])
@pytest.mark.parametrize(("questions", "qid", "answer"), [
    (HELDOUT, "h47", "Outside scope."),
    (EXTERNAL, "x02", "The probability of harm combined with its severity."),
])
def test_question_selection_and_rescore(runner, monkeypatch, tmp_path, mode, questions, qid, answer):
    # Exercise CLI plumbing with one synthetic saved answer. No model or store.
    async def fake_run(as_of, qs):
        assert [q["id"] for q in qs] == [qid]
        q = qs[0]
        return [{"id": qid, "category": q["category"], "in_scope": q["in_scope"], "guard_ok": True,
                 "fully_correct": True, "latency_s": 0.1, "llm_calls": 0, "answer": answer, "citations": []}]

    monkeypatch.setattr(runner, "OUT", tmp_path)
    monkeypatch.setattr(runner, f"run_{mode}", fake_run)
    monkeypatch.setattr(runner, "provenance", lambda started: {})
    monkeypatch.setattr(sys, "argv", ["run_eval", mode, "--questions", str(questions),
                                     "--only", qid, "--tag", "test"])
    runner.main()
    path = tmp_path / f"{mode}-{questions.stem}-test.json"
    meta = json.loads(path.read_text())["meta"]
    assert meta["questions_file"] == questions.name
    assert meta["questions_sha256"] == hashlib.sha256(questions.read_bytes()).hexdigest()

    runner.rescore([str(path)])
    result = json.loads(path.with_suffix(".rescored.json").read_text())
    assert result["meta"]["rescore_questions"] == {k: meta[k] for k in ("questions_file", "questions_sha256")}
    assert result["rows"][0]["fully_correct"]
    # scores only: the answer stays in the raw run, which the hash identifies
    assert set(result["rows"][0]) <= set(runner.SCORE_FIELDS)
    assert result["meta"]["raw_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    if questions == HELDOUT:
        assert result["rows"][0]["stratum"] == "novel"

    # both report scripts read a scores-only file
    slim = path.with_suffix(".rescored.json")
    for script, arg in (("aggregate_runs.py", f"A={slim}"), ("compare.py", str(slim.with_suffix("")))):
        report = subprocess.check_output([sys.executable, HELDOUT.parent / script, arg], text=True)
        assert ("| " + qid + " | 1/1 |" if script == "aggregate_runs.py" else "questions fully correct") in report

    # Explicit selection also works for an untagged result without provenance.
    legacy = tmp_path / "imported.json"
    legacy.write_text(json.dumps({"rows": json.loads(path.read_text())["rows"]}))
    monkeypatch.setattr(sys, "argv", ["run_eval", "rescore", "--questions", str(questions), str(legacy)])
    runner.main()
    assert (tmp_path / f"imported-{questions.stem}.rescored.json").is_file()


@pytest.mark.parametrize(('file', 'qid', 'answer', 'correct'), [
    ('heldout', 'h08', 'No, credit assessment is not considered high-risk.', False),
    ('heldout', 'h23', 'No, vocational training admission is not considered high-risk.', False),
    ('questions', 'q10', 'No. Credit assessment is high-risk only in theory.', False),
    ('heldout', 'h08', 'Credit assessment is high-risk.', True),
    ('heldout', 'h23', 'Education admissions are high-risk.', True),
    ('heldout', 'h52', 'For an SMC the cap is the lower amount: EUR 5,600,000, not the higher EUR 35,000,000.', False),
    ('heldout', 'h25', 'Failure is not harmless: the convenience feature is a safety component too.', False),
    ('heldout', 'h25', 'The convenience feature is not a safety component. The other qualifies because its failure endangers safety.', True),
    ('external', 'x14', 'Annex III high-risk rules apply from 2 December 2027.', True),
    ('external', 'x14', 'Chapter III Sections 1 to 3 except Article 6(5).', False),
    ('external', 'x03', 'Providers and deployers must support AI literacy for their staff.', True),
])
def test_review_scoring(runner, file, qid, answer, correct):
    from aiact.scoring import score_row
    q = next(q for q in runner.load(ROOT / f'eval/{file}.yaml')[1] if q['id'] == qid)
    assert score_row(q, answer, [], [], None, True)['fully_correct'] is correct


def test_heldout_strata(runner):
    qs = runner.load(HELDOUT)[1]
    assert {q['id'] for q in qs if q['stratum'] == 'paraphrase'} == {
        *(f'h{i:02}' for i in range(1, 13)), 'h51', 'h52'}
    assert sum(q['stratum'] == 'novel' for q in qs) == 38


@pytest.mark.parametrize("path", ["README.md", "docs/EVAL_JOURNAL.md"])
def test_heldout_floor_selection_is_disclosed(path):
    report = " ".join((ROOT / path).read_text().lower().split())
    assert "never tuned on" not in report and "nothing was tuned on" not in report
    assert "novel held-out" in report
    assert "primary metric" in report
    assert re.search(r"\bfloor\b.{0,30}\b1\.0\b", report)


def test_annex_i_example_and_machinery_caveat(runner):
    from aiact.tools.deadlines import compute_deadline
    for path, qid in [(HELDOUT, 'h04'), (ROOT / 'eval/questions.yaml', 'q06')]:
        q = next(q for q in runner.load(path)[1] if q['id'] == qid)
        assert 'medical device' in q['question']
    note = compute_deadline('high_risk_annex_i')['note']
    assert 'machinery' in note.lower() and 'Section B' in note and '2(2)' in note
    assert 'Omnibus Art. 1(2)' in note
    assert 'Art. 6(1), Art. 60a and Arts. 102 to 112' in note
    assert 'Arts. 57, 58 and 59 apply only insofar as the sectoral legislation incorporates' in note


@pytest.mark.parametrize(("grounded", "pair", "invalid", "missing"), [
    (None, False, ["Amendment", "Clipped"], ["EUR 222,000", "EUR 333,000"]),
    (None, True, ["Base", "Clipped"], ["EUR 111,000", "EUR 333,000"]),
    (False, False, ["Clipped"], ["EUR 333,000"]),
])
def test_rescore_replays_writer_settings_and_amendment_policy(
        runner, tmp_path, monkeypatch, grounded, pair, invalid, missing):
    # Claims fit two blocks (3,000 chars), free text fits all three eligible blocks.
    # A third ranked passage must stay clipped even if the live rerank limit is higher.
    settings = {"quote_claims": True, "rerank_k": 2, "evidence_budget_by_mode": True,
                "llm_num_ctx": 6136, "max_tokens_claims": 1800, "max_tokens_text": 1300,
                "max_tokens_structured": 1200}
    live = runner.get_settings()
    monkeypatch.setattr(live, "quote_claims", False)
    monkeypatch.setattr(live, "rerank_k", 5)
    monkeypatch.setattr(live, "llm_num_ctx", 16384)
    meta = {"settings": settings, "grounded": grounded, "pair_amendments": pair}
    base = {"id": "base", "source": "ai_act", "ref": "Article 1", "doc_type": "article",
            "citation": "Base", "text": "1. EUR 111,000 " + "x" * 1200}
    passages = [dict(base, id="first", ref="Article 2", citation="First", text="x" * 1200),
                base, dict(base, id="third", ref="Article 3", citation="Clipped", text="EUR 333,000"),
                {"id": "amend", "source": "omnibus", "citation": "Amendment", "linked": True,
                 "doc_type": "amendment", "amends": ["Article 1"], "text": "EUR 222,000 " + "x" * 1200}]
    row = {"id": "q01", "latency_s": 0, "llm_calls": 0, "in_scope": True,
           "answer": "EUR 111,000 [Base]. EUR 222,000 [Amendment]. EUR 333,000 [Clipped].",
           "citations": ["Base", "Amendment", "Clipped"],
           "results": [{"id": 0, "kind": "search", "output": {"passages": passages}}]}
    path = tmp_path / "history.json"
    path.write_text(json.dumps({"meta": meta, "rows": [row]}))
    runner.rescore([str(path)])
    (replayed,) = json.loads(path.with_suffix(".rescored.json").read_text())["rows"]
    assert replayed["invalid_citations"] == invalid
    assert replayed["ungrounded_figures"] == missing
    assert (live.quote_claims, live.rerank_k, live.llm_num_ctx) == (False, 5, 16384)


def test_replan_retains_tool_result_without_retroactively_showing_it(runner, tmp_path):
    results = [
        {"id": 0, "round": 0, "kind": "fine", "output": {"explanation": "Fine tiers"}},
        {"id": 1, "round": 1, "kind": "search", "output": {"passages": [
            {"id": "article:0", "doc_type": "article", "citation": "Article 1", "text": "x" * 60}]}},
    ]
    meta = {"settings": {"llm_num_ctx": 5660}}  # 84 chars, enough for either block
    _, labels = runner.build_evidence(results, settings=runner._evidence_settings(meta))
    assert set(labels) == {"fine_calculator"}
    row = {"id": "q01", "latency_s": 0, "llm_calls": 0, "in_scope": True,
           "answer": "Tiers [fine_calculator].", "citations": ["fine_calculator"], "results": results}
    path = tmp_path / "replan.json"
    for saved, expected in [(meta, ["fine_calculator"]), (dict(meta, tools_first=True), [])]:
        path.write_text(json.dumps({"meta": saved, "rows": [row]}))
        runner.rescore([str(path)])
        (replayed,) = json.loads(path.with_suffix(".rescored.json").read_text())["rows"]
        assert replayed["invalid_citations"] == expected


def test_failed_tool_fallback_label_only_rescore_and_parent_embedded_labels(runner, tmp_path):
    from aiact.evidence import citation_label, citation_valid

    # An errored round-0 tool must not outrank a round-1 search when the budget fits only one block.
    failed_tool = [
        {"id": 0, "round": 0, "kind": "fine", "query": "fine", "error": "invalid args"},
        {"id": 1, "round": 1, "kind": "search", "output": {"passages": [
            {"id": "article:0", "doc_type": "article", "citation": "Article 1", "text": "x" * 50}]}},
    ]
    meta = {"settings": {"llm_num_ctx": 5660}}  # 84 chars
    evidence, labels = runner.build_evidence(failed_tool, settings=runner._evidence_settings(meta))
    assert set(labels) == {"Article 1"}
    assert "invalid args" not in evidence

    # Label-only set[str] validation and rescore path (saved runs without passage text).
    label_set = {"fine_calculator", "AI Act Article 27", "AI Act Annex III(3)"}
    assert citation_valid("fine_calculator", label_set)
    assert not citation_valid("fine_calculator(7)", label_set)
    assert citation_label("AI Act Annex III(3)(a)", label_set) == "AI Act Annex III(3)"
    assert citation_valid("AI Act Article 27(1)(a)-(c)", label_set)
    assert not citation_valid("AI Act Article 27(invalid)", label_set)

    row = {
        "id": "q01", "latency_s": 0, "llm_calls": 0, "in_scope": True,
        "answer": "Rule [AI Act Annex III(3)(a)] and [fine_calculator(7)].",
        "citations": ["AI Act Annex III(3)(a)", "fine_calculator(7)"],
        "evidence_labels": sorted(label_set),
    }
    path = tmp_path / "label_only.json"
    path.write_text(json.dumps({"meta": {}, "rows": [row]}))
    runner.rescore([str(path)])
    (replayed,) = json.loads(path.with_suffix(".rescored.json").read_text())["rows"]
    assert replayed["citation_check"] == "label"
    assert replayed["invalid_citations"] == ["fine_calculator(7)"]

    # Parent-embedded labels match their own parent prefix, not a different parent.
    annex = {"AI Act Annex III(3)": "3. Education:\n(a) admissions"}
    assert citation_label("AI Act Annex III(3)(a)", annex) == "AI Act Annex III(3)"
    assert not citation_valid("AI Act Annex III(3)(b)", annex)
    assert not citation_valid("AI Act Annex III(3)(a)", {"AI Act Annex III(3)": "4. Other:\n(a) work"})
