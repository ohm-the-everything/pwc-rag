"""The real Store on an in-memory Qdrant with a small hand-written corpus. The embedding models
are replaced by word counts, so no model or index is needed."""

import re
from types import SimpleNamespace

import numpy as np
import pytest
from qdrant_client import QdrantClient, models

from aiact.config import base_settings
from aiact.ingest.parse import Chunk
from aiact.retrieval.query import Reference
from aiact.retrieval.store import Passage, Store, _document_order

DENSE_WORDS, SPARSE_WORDS = ("penalty", "robot"), ("sandbox", "robot")


def _counts(text, words):
    found = re.findall(r"[a-z]+", text.lower())
    return np.array([float(found.count(w)) for w in words])


def _dense(texts, **_):  # the last dimension only keeps the vector from being zero
    return [np.append(_counts(t, DENSE_WORDS), 0.01)
            for t in ([texts] if isinstance(texts, str) else texts)]


def _sparse(texts, **_):
    counts = [_counts(t, SPARSE_WORDS) for t in ([texts] if isinstance(texts, str) else texts)]
    return [SimpleNamespace(indices=np.flatnonzero(c), values=c[c > 0]) for c in counts]


def _new_store(**settings):
    s = Store(base_settings().model_copy(update=settings))
    s.client = QdrantClient(":memory:")
    s.dense = SimpleNamespace(embed=_dense, query_embed=_dense)
    s.sparse = SimpleNamespace(embed=_sparse, query_embed=_sparse)
    return s


def _article(n, title, text, part=0, source="ai_act", **extra):
    return Chunk(f"{source}:article-{n}:{part}", source, "article", f"Article {n}", title, text,
                 part=part, **extra)


def _annex(numeral, point, text, part, section="", chapter=""):
    return Chunk(f"ai_act:annex-{numeral}-{section}{point}:0", "ai_act", "annex", f"Annex {numeral}",
                 "Machinery list" if numeral == "I" else "Areas of use", text, chapter=chapter,
                 part=part, point=point, section=section, locations=[(point,)])


def _amendment(n, target, text):
    return Chunk(f"omnibus:amendment-{n}:0", "omnibus", "amendment", f"Amendment {n}", "", text,
                 amends=[target], locations=[(str(n),)])


# Stored out of document order on purpose: the lookups must sort.
CORPUS = [
    _article(5, "Prohibited practices", "2. Third.", part=2, locations=[("2",)]),
    _article(5, "Prohibited practices", "1. First.", part=0, locations=[("1",), ("1", "a")]),
    _article(5, "Prohibited practices", "(b) Second.", part=1, locations=[("1", "b")]),
    _article(57, "Regulatory sandboxes", "A sandbox helps testing."),
    _article(58, "Regulatory duties of deployers", "Duties."),
    _article(59, "Regulatory duties of importers", "Duties.",
             chapter="CHAPTER VI / Section 2 Market surveillance bodies"),
    _article(99, "Penalties", "The penalty is a fine. Penalty tiers follow."),
    _article(4, "Literacy", "AI literacy."),
    _article(4, "Entry into force", "This Regulation enters into force.", source="omnibus"),
    _annex("III", "10", "10. Tenth.", part=2),
    _annex("III", "2", "2. Second.", part=1),
    _annex("III", "1", "1. First.", part=0),
    _annex("I", "1", "1. B-one.", part=1, section="B"),
    _annex("I", "1", "1. A-one.", part=0, section="A"),
    _amendment(8, "Article 6", "Article 6 is amended."),
    _amendment(9, "Article 50", "Article 50 is amended; robot, robot."),
    Chunk("ai_act:recital-1:0", "ai_act", "recital", "Recital 1", "", "About Article 6.",
          amends=["Article 6"]),
]


@pytest.fixture(scope="module")
def store():
    s = _new_store(retrieve_k=3, rerank_k=2)
    s.build(CORPUS)
    return s


def _cites(passages):
    return [p.citation for p in passages]


def _texts(passages):
    return [p.text for p in passages]


# --------------------------------------------------------------------------- search and rerank


def test_dense_and_sparse_search_use_their_own_vectors(store):
    assert _cites(store.search("penalty", k=1, mode="dense")) == ["AI Act Article 99"]
    assert _cites(store.search("sandbox", k=1, mode="sparse")) == ["AI Act Article 57"]


def test_hybrid_search_joins_both_rankings(store):
    found = store.search("penalty sandbox", k=2)
    assert set(_cites(found)) == {"AI Act Article 99", "AI Act Article 57"}
    assert all(p.score > 0 for p in found)
    # first in both lists beats first in one
    assert _cites(store.search("robot", k=1)) == ["Omnibus Art. 1(9) → Article 50"]


def test_search_returns_the_configured_number_by_default(store):
    for mode in ("hybrid", "dense"):  # sparse finds only chunks that share a word
        assert len(store.search("penalty", mode=mode)) == 3


@pytest.mark.parametrize("mode", ["hybrid", "dense", "sparse"])
def test_search_respects_the_filter(store, mode):
    flt = models.Filter(must=[models.FieldCondition(
        key="source", match=models.MatchValue(value="omnibus"))])
    found = store.search("penalty robot", k=10, mode=mode, flt=flt)
    assert found and {p.source for p in found} == {"omnibus"}


def test_rerank_orders_by_score_and_sees_the_heading(store, monkeypatch):
    seen = []

    def rerank(query, docs):
        seen.append((query, docs))
        return iter([1, 3, 2])

    monkeypatch.setitem(store.__dict__, "reranker", SimpleNamespace(rerank=rerank))
    passages = [Passage(id=i, citation=f"Cite {i}", ref="", source="ai_act", doc_type="article",
                        title=f"Title {i}", text=f"text {i}", amends=[]) for i in "abc"]
    assert [(p.id, p.rerank_score) for p in store.rerank("q", passages)] == [("b", 3.0), ("c", 2.0)]
    assert [p.id for p in store.rerank("q", passages, k=1)] == ["b"]
    assert seen[0] == ("q", [f"Cite {i} Title {i}\ntext {i}" for i in "abc"])
    assert store.rerank("q", []) == [] and len(seen) == 2


# --------------------------------------------------------------------------- exact lookups


def test_amendments_for_finds_only_amendments_of_the_named_provisions(store):
    assert _cites(store.amendments_for(["Article 6"])) == ["Omnibus Art. 1(8) → Article 6"]
    assert len(store.amendments_for(["Article 6", "Article 50"])) == 2
    assert store.amendments_for(["Article 7"]) == [] == store.amendments_for([])


def test_by_refs_reads_the_ai_act_only(store):
    assert _texts(store.by_refs(["Article 4"])) == ["AI literacy."]
    assert len(store.by_refs(["Article 5", "Annex III"])) == 6
    assert len(store.by_refs(["Article 5", "Annex III"], limit=2)) == 2
    assert store.by_refs([]) == []


@pytest.mark.parametrize("limit", [1, 24])  # 1: every chunk is found across several pages
def test_provision_chunks_are_complete_and_in_document_order(store, limit):
    def texts(source, provision):
        return _texts(store.provision_chunks(source, provision, limit=limit))

    assert texts("ai_act", "Article 5") == ["1. First.", "(b) Second.", "2. Third."]
    assert texts("ai_act", "Annex III") == ["1. First.", "2. Second.", "10. Tenth."]
    assert texts("ai_act", "Annex I") == ["1. A-one.", "1. B-one."]
    assert texts("ai_act", "Article 5(1)") == ["1. First.", "(b) Second."]
    assert texts("omnibus", "Article 1(8)") == ["Article 6 is amended."]


def test_provision_chunks_fall_back_to_the_parent(store):
    assert _texts(store.provision_chunks("ai_act", "Article 5(1)(b)(iv)")) == ["(b) Second."]
    assert len(store.provision_chunks("ai_act", "Article 5 (9)")) == 3
    assert store.provision_chunks("ai_act", "Article 500(1)") == []


def test_lookup_reference(store):
    def texts(source, provision="", limit=5):
        return _texts(store.lookup_reference(Reference(source, provision), "penalty", limit))

    assert texts("ai_act", "Article 5(1)(b)") == ["(b) Second."]
    assert texts("omnibus", "Article 4") == ["This Regulation enters into force."]
    assert texts("omnibus", "Amendment 8") == ["Article 6 is amended."]  # by ref, not reference
    assert len(texts("ai_act", "Article 5", limit=2)) == 2
    # a regulation without a provision: search inside that regulation
    found = store.lookup_reference(Reference("omnibus"), "penalty", 2)
    assert len(found) == 2 and {p.source for p in found} == {"omnibus"}


def test_article_text_joins_the_chunks_in_order(store):
    assert store.article_text("AI Act Article 5") == "1. First.\n(b) Second.\n2. Third."
    assert store.article_text("AI Act Article 500") is None


# --------------------------------------------------------------------------- headings


def test_match_headings_needs_two_words_or_the_whole_title(store):
    assert _cites(store.match_headings("Which penalties apply?")) == ["AI Act Article 99"]
    assert store.match_headings("Which regulatory rules apply?") == []  # one word of several
    assert store.match_headings("") == [] == store.match_headings("Is it so?")


def test_match_headings_prefers_rare_words_and_returns_one_chunk_per_provision(store):
    # "sandbox" is in one title, "duties" in two, "regulatory" in three
    found = store.match_headings("regulatory sandboxes and regulatory duties of deployers")
    assert _cites(found) == ["AI Act Article 58", "AI Act Article 57", "AI Act Article 59"]
    assert len(store.match_headings("regulatory sandboxes and duties", limit=1)) == 1
    assert _texts(store.match_headings("prohibited practices")) == ["1. First."]
    assert len(store.match_headings("areas of use")) == 1  # Annex III, once


def test_match_headings_reads_the_section_name(store):
    assert _cites(store.match_headings("market surveillance")) == ["AI Act Article 59"]
    assert store.match_headings("market") == []
    # equal titles: the section decides
    assert _cites(store.match_headings("regulatory duties market"))[0] == "AI Act Article 59"


def test_heading_catalogue_follows_a_rebuild():
    s = _new_store()
    s.build([_article(99, "Penalties", "old")])
    assert _texts(s.match_headings("penalties")) == ["old"]
    catalogue = s._headings
    s.match_headings("penalties")
    assert s._headings is catalogue  # read once per index
    s.build([_article(98, "Literacy", "new")])
    assert s.match_headings("penalties") == [] and _texts(s.match_headings("literacy")) == ["new"]


def test_heading_catalogue_reads_every_page():
    s = _new_store()
    s.build([_article(n, "Filler", "x") for n in range(1, 300)] + [_article(300, "Penalties", "last")])
    assert _texts(s.match_headings("penalties")) == ["last"]


def test_match_headings_picks_the_best_chunk_of_a_provision():
    def sections(*names):
        s = _new_store()
        s.build([_annex("I", str(i), f"point {i}", part=0, chapter=f"ANNEX I / Section {i} {name}")
                 for i, name in enumerate(names)])
        return _texts(s.match_headings("machinery list for lifts and toys"))

    assert sections("Boats", "Lifts and toys") == ["point 1"]
    assert sections("Boats", "Planes") == ["point 0"]  # equal: the first one


def test_document_order_puts_unnumbered_chunks_first():
    def passage(id_, point=""):
        return Passage(id=id_, citation="", ref="Annex I", source="ai_act", doc_type="annex",
                       title="", text="", amends=[], point=point)

    ordered = [passage("intro"), passage("a:1"), passage("a:5"), passage("a:0", "1")]
    assert sorted(reversed(ordered), key=_document_order) == ordered


# --------------------------------------------------------------------------- index build


def test_failed_build_keeps_the_old_index(monkeypatch):
    s = _new_store()
    live = s.build(CORPUS[:2])
    monkeypatch.setattr(s.client, "upload_points", lambda *a, **k: None)  # nothing arrives
    with pytest.raises(RuntimeError, match="incomplete"):
        s.build(CORPUS[:3])
    assert s.live_collection() == live and s.count() == 2
    assert [c.name for c in s.client.get_collections().collections] == [live]


def test_first_build_replaces_a_collection_that_holds_the_alias_name():
    s = _new_store()
    s.client.create_collection(s.s.collection, vectors_config=models.VectorParams(
        size=2, distance=models.Distance.COSINE))
    assert s.live_collection() is None and not s.is_current("x", 0)
    target = s.build(CORPUS[:2])
    assert s.live_collection() == target and s.count() == 2


def test_index_without_an_alias_is_still_readable():
    s = _new_store()
    s.client.create_collection(s.s.collection, vectors_config={})
    s.client.upsert(s.s.collection, [models.PointStruct(
        id=0, vector={}, payload=_article(99, "Penalties", "text").to_payload())])
    assert s.article_text("AI Act Article 99") == "text"
    assert _texts(s.match_headings("penalties")) == ["text"]


def test_is_current_accepts_a_collection_without_a_build_id():
    s = _new_store()
    fp = s.fingerprint(CORPUS)
    s.client.create_collection(f"{s.s.collection}_{fp}", vectors_config={})
    s.client.update_collection_aliases([models.CreateAliasOperation(create_alias=models.CreateAlias(
        collection_name=f"{s.s.collection}_{fp}", alias_name=s.s.collection))])
    assert s.is_current(fp, 0) and not s.is_current(fp, 1) and not s.is_current("other", 0)


def test_error_after_the_switch_does_not_delete_the_live_index(monkeypatch):
    s = _new_store()
    old = s.build(CORPUS[:2])
    delete, calls = s.client.delete_collection, []

    def fail_once(name):
        calls.append(name)
        if len(calls) == 1:
            raise ConnectionError("lost")
        return delete(name)

    monkeypatch.setattr(s.client, "delete_collection", fail_once)
    with pytest.raises(ConnectionError):
        s.build(CORPUS[:3])
    assert calls == [old] and s.count() == 3


@pytest.mark.parametrize("model", ["dense", "sparse"])
def test_missing_vectors_stop_the_build(model):
    s = _new_store()
    embed = getattr(s, model).embed
    getattr(s, model).embed = lambda texts, **k: embed(texts)[:-1]
    with pytest.raises(ValueError, match="shorter"):
        s.build(CORPUS[:3])
    assert s.client.get_collections().collections == []


def test_missing_rerank_scores_are_an_error(store, monkeypatch):
    monkeypatch.setitem(store.__dict__, "reranker", SimpleNamespace(rerank=lambda q, docs: [1.0]))
    with pytest.raises(ValueError, match="shorter"):
        store.rerank("q", store.by_refs(["Article 5"]))


@pytest.mark.parametrize("use_reranker", [True, False])
def test_warmup_loads_the_models_that_are_used(monkeypatch, use_reranker):
    s, calls = _new_store(use_reranker=use_reranker), []
    monkeypatch.setattr(s, "search", lambda query, k: calls.append(k))
    s.reranker = SimpleNamespace(rerank=lambda q, docs: iter([calls.append("rerank")]))
    s.warmup()
    assert calls == [1, "rerank"][:1 + use_reranker]
