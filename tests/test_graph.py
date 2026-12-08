"""Graph paths with the dummy LLM and an in-memory fake store (no index, no model)."""

import pytest

from aiact.graph import main_graph, rag_subgraph
from aiact.graph.state import Subtask
from aiact.retrieval.store import Passage


def _p(cit, ref, text, score, source="ai_act", doc_type="article", amends=()):
    return Passage(id=cit, citation=cit, ref=ref, source=source, doc_type=doc_type, title="",
                   text=text, amends=list(amends), score=score)


class FakeStore:
    def search(self, query, k=None, mode="hybrid", flt=None):
        return [_p("AI Act Annex III(4)", "Annex III", "4. Employment ... recruitment", 0.9),
                _p("AI Act Article 6", "Article 6", "Classification rules for high-risk", 0.8),
                _p("AI Act Recital 1", "Recital 1", "unrelated", 0.1, doc_type="recital")]

    def rerank(self, query, passages, k=None):
        for p, s in zip(passages, (5.0, 4.0, -3.0), strict=False):
            p.rerank_score = s
        return passages[: k or 5]

    def amendments_for(self, refs):
        if "Article 6" in refs:
            return [_p("Omnibus Art. 1(8) → Article 6", "Amendment 8", "1a. ...", 0,
                       source="omnibus", doc_type="amendment", amends=["Article 6"])]
        return []

    def by_refs(self, refs, limit=6):
        return []


@pytest.fixture(autouse=True)
def fake_store(monkeypatch):
    monkeypatch.setattr(rag_subgraph, "get_store", lambda: FakeStore())


async def test_full_path_multi_part_question():
    q = "We sell a CV-screening tool. Is it high-risk, from when must we comply, and what is our maximum fine at €2bn turnover?"
    out = await main_graph.graph.ainvoke({"question": q, "today": "2026-12-08"})
    kinds = sorted(r["kind"] for r in out["results"])
    assert kinds == ["deadline", "fine", "search"]
    nodes = [e["node"] for e in out["trace"]]
    for n in ("guard", "planner", "run_subtask", "retrieve", "rerank", "link_amendments",
              "grade", "synthesizer", "verifier"):
        assert n in nodes
    search = next(r for r in out["results"] if r["kind"] == "search")
    assert any(p.get("linked") for p in search["output"]["passages"])  # amendment joined
    assert "60,000,000" in out["answer"] and out["verdict"]["action"] == "accept"


async def test_out_of_scope_is_refused():
    out = await main_graph.graph.ainvoke({"question": "What is the best pizza in Budapest?"})
    assert out["in_scope"] is False and "only help" in out["answer"]
    assert [e["node"] for e in out["trace"]] == ["guard", "refuse"]


def test_plan_validation_repairs_tool_calls():
    fixed = main_graph.validate_plan(
        [Subtask(kind="fine", query="fine", violation_type="operator_obligation"),
         Subtask(kind="deadline", query="when", obligation=None),
         Subtask(kind="search", query="x"), Subtask(kind="search", query="X")],
        "max fine at €2bn turnover?", 4)
    assert fixed[0].kind == "fine" and fixed[0].annual_turnover_eur == 2e9
    assert fixed[1].kind == "search"  # deadline without obligation -> search
    assert len(fixed) == 3  # duplicate search dropped


def test_parse_turnover():
    assert main_graph.parse_turnover("turnover of €2bn") == 2e9
    assert main_graph.parse_turnover("EUR 40 million turnover") == 4e7
    assert main_graph.parse_turnover("Article 6") is None


def test_amount_and_date_matching():
    assert main_graph.mentions_amount("up to €60 million", 6e7)
    assert main_graph.mentions_amount("EUR 2,800,000", 2.8e6)
    assert not main_graph.mentions_amount("EUR 15m", 6e7)
    assert main_graph.mentions_date("from 2 December 2027", "2027-12-02")


async def test_reranker_grading_without_llm_and_rewrite_on_weak_results(monkeypatch):
    from aiact.config import get_settings
    monkeypatch.setattr(get_settings(), "grade_mode", "reranker")
    out = await rag_subgraph.rag_graph.ainvoke({"query": "CV screening"})
    cits = [p["citation"] for p in out["relevant"]]
    assert "AI Act Recital 1" not in cits  # below the floor
    assert "Omnibus Art. 1(8) → Article 6" in cits  # amendment of a kept article
    assert out["retries"] == 0 and out["grading"] == "reranker"

    monkeypatch.setattr(get_settings(), "rerank_floor", 10.0)  # nothing passes -> rewrite once
    out = await rag_subgraph.rag_graph.ainvoke({"query": "CV screening"})
    assert out["retries"] == 1 and all(p.get("weak") for p in out["relevant"])


def test_citation_parsing_and_validation():
    ans = "x [deadline_calculator, AI Act Article 99] y [AI Act Article 26(2)] [Omnibus Art. 1(40) → Article 113]"
    cits = main_graph.extract_citations(ans)
    assert cits == ["deadline_calculator", "AI Act Article 99", "AI Act Article 26(2)",
                    "Omnibus Art. 1(40) → Article 113"]
    labels = {"deadline_calculator", "AI Act Article 99", "AI Act Article 26"}
    assert main_graph.citation_valid("AI Act Article 26(2)", labels)
    assert not main_graph.citation_valid("AI Act Article 260", labels)
