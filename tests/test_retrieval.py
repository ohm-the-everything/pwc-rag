from types import SimpleNamespace

import pytest

from aiact.config import get_settings
from aiact.graph.rag_subgraph import _with_list_continuations
from aiact.grounding import quote_found
from aiact.ingest.parse import load_corpus
from aiact.retrieval.query import (
    Reference,
    extract_references,
    heading_words,
    reciprocal_rank_fusion,
)
from aiact.retrieval.store import Passage


@pytest.mark.parametrize(("question", "expected"), [
    ("Article 10 and Art. 5 (1)(H)(iii), Article 10", [
        Reference("ai_act", "Article 10"), Reference("ai_act", "Article 5(1)(h)(iii)"),
    ]),
    ("Annex iii point 4; Annex V(2); Recital 33", [
        Reference("ai_act", "Annex III(4)"), Reference("ai_act", "Annex V(2)"),
        Reference("ai_act", "Recital 33"),
    ]),
    ("Art. 1(38) of Regulation (EU) 2026/1744 modifies Article 99", [
        Reference("omnibus", "Article 1(38)"), Reference("ai_act", "Article 99"),
        Reference("omnibus"),
    ]),
    ("Article 7 of Regulation 2016/679", []),
    ("Regulation 2026/1744, Article 2; Annex III point 4(a)", [
        Reference("omnibus", "Article 2"), Reference("ai_act", "Annex III(4)(a)"),
        Reference("omnibus"),
    ]),
    ("Compare Reg. 2024/1689 and Regulation 2026/1744", [
        Reference("ai_act"), Reference("omnibus"),
    ]),
])
def test_extract_references(question, expected):
    assert extract_references(question) == expected


def test_rrf_merges_rankings_and_counts_each_id_once_per_list():
    def passage(id_):
        return Passage(id=id_, citation="", ref="", source="", doc_type="",
                       title="", text="", amends=[], score=10)

    a, b, c = map(passage, "abc")
    fused = reciprocal_rank_fusion([[a, b], [c, b, b]])
    assert [p.id for p in fused] == ["b", "a", "c"]
    assert [p.score for p in fused] == pytest.approx([2 / 62, 1 / 61, 1 / 61])
    assert b.score == 10
    assert reciprocal_rank_fusion([[]]) == []


def test_breadcrumbs_and_nested_lead_ins_preserve_verbatim_evidence():
    chunks = load_corpus(get_settings().raw_dir)
    article_10 = next(c for c in chunks if c.ref == "Article 10" and ("3",) in c.locations)
    breadcrumb = article_10.bm25_text().splitlines()[0]
    assert breadcrumb.startswith("Regulation (EU) 2024/1689 > Chapter III")
    assert " > Section 2" in breadcrumb
    assert " > Article 10 > paragraph 3" in breadcrumb

    chunk = next(c for c in chunks if c.ref == "Article 5" and c.text.startswith("(iii)"))
    payload = chunk.to_payload()
    assert "Article 5(1)(h)(iii)" in payload["references"]
    assert "paragraph 1 > point h > point iii" in chunk.bm25_text()
    assert "The following AI practices shall be prohibited:" in chunk.bm25_text()
    assert "unless and in so far as such use is strictly necessary" in chunk.bm25_text()
    assert chunk.embed_text() == (
        f"AI Act (Reg. 2024/1689) — Article 5: {chunk.title}\n{chunk.text}"
    )
    passage = Passage.from_point(SimpleNamespace(payload=payload))
    assert passage.text == chunk.text
    assert quote_found("the localisation or identification of a person suspected", passage.text)
    assert not quote_found("The following AI practices shall be prohibited", passage.text)
    assert not quote_found("unless and in so far as such use is strictly necessary", passage.text)


def test_rerank_keeps_an_open_list_with_its_own_continuation():
    chunks = [c for c in load_corpus(get_settings().raw_dir)
              if c.source == "ai_act" and c.ref == "Article 5"]
    passages = [Passage.from_point(SimpleNamespace(payload=chunks[i].to_payload()))
                for i in (0, 3, 1)]
    for passage, score in zip(passages, [7.2, 7.1, 6.5], strict=True):
        passage.rerank_score = score
    top = _with_list_continuations(passages, k=2, floor=1.0)
    assert [p.id for p in top] == [chunks[0].id, chunks[1].id]
    assert "untargeted scraping" in top[1].text
    assert _with_list_continuations(passages, k=2, floor=7.0) == passages[:2]


def test_heading_lookup_keeps_distinct_content_words():
    assert heading_words("What are the obligations for AI system providers?") == {
        "obligation", "provider"}


def test_open_list_at_budget_edge_is_never_separated():
    from dataclasses import replace
    p = Passage(id='chunk:0', citation='AI Act Article 5', ref='Article 5', source='ai_act',
                doc_type='article', title='', text='ordinary', score=1, rerank_score=5, amends=[])
    ranked = [p, replace(p, id='chunk:10', text='The following:'),
              replace(p, id='chunk:11', text='(a) first item')]
    top = _with_list_continuations(ranked, k=2, floor=1)
    assert ('chunk:10' in [p.id for p in top]) == ('chunk:11' in [p.id for p in top])
