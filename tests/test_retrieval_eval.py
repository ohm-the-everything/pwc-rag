"""Offline checks for the passage-level retrieval eval: gold resolution and statistics."""

from pathlib import Path

import pytest

from aiact.config import get_settings
from aiact.ingest.parse import load_corpus

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def reval():
    import sys
    sys.path.insert(0, str(ROOT / "eval"))
    try:
        import retrieval_eval
        yield retrieval_eval
    finally:
        sys.path.remove(str(ROOT / "eval"))


@pytest.fixture(scope="module")
def chunks():
    return load_corpus(get_settings().raw_dir)


def test_parse_provision(reval):
    assert reval.parse_provision("AI Act Annex I Section A(11)") == ("ai_act", "Annex I(11)", "A")
    assert reval.parse_provision("Omnibus Art. 1(38)(c), inserting AI Act Article 99(6a)") == (
        "omnibus", "Article 1(38)(c)", "")
    assert reval.parse_provision("AI Act Article 99(4)(a)") == ("ai_act", "Article 99(4)(a)", "")
    with pytest.raises(ValueError):
        reval.parse_provision("GDPR Article 5")


def test_source_comments_attach_to_next_id(reval, tmp_path):
    f = tmp_path / "q.yaml"
    f.write_text('questions:\n  # source: AI Act Article 6(2): "shall be considered"\n'
                 '  # source: Omnibus Art. 1(5): "AI literacy"\n  - id: a1\n    question: x\n'
                 '  - id: a2\n    question: y\n')
    assert reval.source_comments(f) == {
        "a1": [("AI Act Article 6(2)", "shall be considered"), ("Omnibus Art. 1(5)", "AI literacy")],
        "a2": []}


def test_resolve_narrows_by_paragraph_and_quote(reval, chunks):
    warn = []
    para4 = reval.resolve("AI Act Article 99(4)", "", chunks, warn)
    whole = reval.resolve("AI Act Article 99", "", chunks, warn)
    assert para4 and para4 < whole and not warn
    quoted = reval.resolve("AI Act Article 99(4)", "obligations of providers pursuant to Article 16",
                           chunks, warn)
    assert quoted and quoted <= para4 and not warn
    # a sub-point the chunk references do not list falls back to its parent, with a warning
    assert reval.resolve("Omnibus Art. 1(38)(zz)", "", chunks, warn)
    assert warn and "matched at" in warn[-1]
    assert reval.resolve("AI Act Article 999", "", chunks, warn) == frozenset()
    assert "no chunk" in warn[-1]


def test_annex_section_is_respected(reval, chunks):
    warn = []
    a11 = reval.resolve("AI Act Annex I Section A(11)", "on medical devices", chunks, warn)
    assert len(a11) == 1 and not warn
    assert next(c for c in chunks if c.id in a11).section == "A"


def test_calibrated_floor_keeps_the_baseline_share(reval):
    base = [(x, 1.0) for x in (3.0, 2.0, 1.5, 0.5, -1.0)]  # floor 1.0 keeps 3 of 5
    arm = [(x, 1.0) for x in (0.9, 0.8, 0.7, 0.2, 0.1)]
    floor, _, achieved = reval.calibrated_floor(base, arm, 1.0)
    assert sum(x >= floor for x, _ in arm) == 3 and achieved == pytest.approx(0.6)
    assert reval.calibrated_floor([], arm, 1.0)[0] == float("-inf")
    assert sum(x >= reval.calibrated_floor(base, arm, 9.0)[0] for x, _ in arm) == 0
    assert sum(x >= reval.calibrated_floor(base, arm, -9.0)[0] for x, _ in arm) == 5


def test_paired_bootstrap(reval):
    base = {q: {"evidence": 0.5} for q in "abcd"}
    better = {q: {"evidence": 1.0} for q in "abcd"}
    p = reval.paired(base, better, "evidence")
    assert p["delta"] == pytest.approx(0.5) and p["lo"] == pytest.approx(0.5)
    assert (p["wins"], p["losses"], p["n"]) == (4, 0, 4)
    assert reval.paired(base, {}, "evidence") is None


def test_every_gold_entry_resolves(reval, chunks):
    gold, warn = reval.load_gold(chunks)
    assert not [w for w in warn if "no chunk" in w and "Article 113" not in w]
    dev = gold["dev"]
    assert set(dev) >= {"q01", "q02", "q05", "q16"}
    assert all(g for q in dev.values() for g in q["gold"])


def test_unknown_gold_id_is_an_error(reval, chunks, monkeypatch, tmp_path):
    f = tmp_path / "gold.yaml"
    f.write_text('questions:\n  Q01:\n    - ["AI Act Article 6(2)"]\n')
    monkeypatch.setattr(reval, "GOLD_FILE", f)
    with pytest.raises(ValueError, match="Q01"):
        reval.load_gold(chunks)


def test_min_of_counts_provisions_not_chunks(reval, chunks):
    gold, _ = reval.load_gold(chunks)
    (item,) = gold["dev"]["q02"]["gold"]
    assert item.need == 3 and len(item.groups) == 8
    # chunk 0 holds points (a)-(c): three practices on its own
    assert reval._hit([item], ["ai_act:article-5:0"]) == 1.0
    # chunk 3 holds only the (h)(iii) exception, no practice: nothing
    assert reval._hit([item], ["ai_act:article-5:3"]) == 0.0
    assert reval._hit([item], ["ai_act:article-5:2"]) == 1.0  # (f), (g), (h)


def test_q11_exception_chunk_alone_is_not_the_prohibition(reval, chunks):
    gold, _ = reval.load_gold(chunks)
    prohibition = gold["dev"]["q11"]["gold"][0]
    assert prohibition.score({"omnibus:amendment-7:2"}) == 0


def test_calibration_is_weighted_and_tie_aware(reval):
    base = [(2.0, 1.0), (2.0, 1.0), (0.0, 1.0), (0.0, 1.0), (0.0, 1.0)]  # floor 1 keeps 2/5
    arm = [(0.9, 1.0), (0.8, 1.0), (0.8, 1.0), (0.8, 1.0), (0.8, 1.0)]
    floor, target, achieved = reval.calibrated_floor(base, arm, 1.0)
    assert target == pytest.approx(0.4)
    assert floor == 0.9 and achieved == pytest.approx(0.2)  # closest achievable, not 5/5
    # weights, not occurrence counts: a heavily repeated question does not move the floor
    heavy = [(5.0, 0.1)] * 10 + [(0.0, 1.0)]
    _, t, _ = reval.calibrated_floor(heavy, arm, 1.0)
    assert t == pytest.approx(0.5)


def test_writer_selection_applies_caps_and_budget(reval, monkeypatch):
    def passage(i, linked=False, n=1000):
        return {"id": f"p{i}", "citation": f"AI Act Article {i}", "title": "", "doc_type": "article",
                "text": "x" * n, "linked": linked, "rerank_score": 5.0}
    ranked = [passage(i) for i in range(7)] + [passage(10 + i, linked=True) for i in range(6)]
    monkeypatch.setattr(reval.writer_evidence, "evidence_budget_chars", lambda: 10**6)
    ids = [pid for pid, _ in reval.writer_selection(ranked)]
    assert ids == [f"p{i}" for i in range(5)] + [f"p{10 + i}" for i in range(4)]
    monkeypatch.setattr(reval.writer_evidence, "evidence_budget_chars", lambda: 3500)
    assert len(reval.writer_selection(ranked)) == 3  # ~1,030 chars per block
