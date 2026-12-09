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

    def lookup_reference(self, ref, question, limit):
        return []

    def match_headings(self, question):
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


async def test_retrieval_keeps_user_question_after_query_rewrite(monkeypatch):
    class RecordingStore(FakeStore):
        def search(self, query, k=None, mode="hybrid", flt=None):
            searched.append(query)
            return super().search(query, k, mode, flt)

    searched = []
    monkeypatch.setattr(rag_subgraph, "get_store", RecordingStore)
    monkeypatch.setattr(rag_subgraph.get_settings(), "rerank_floor", 10.0)
    question = "Is credit scoring high-risk?"
    planned = "employment recruitment"
    out = await rag_subgraph.rag_graph.ainvoke({"question": question, "query": planned})
    assert out["retries"] == 1
    assert searched == [question, planned, question, out["query"]]


def test_citation_parsing_and_validation():
    ans = "x [deadline_calculator, AI Act Article 99] y [AI Act Article 26(2)] [Omnibus Art. 1(40) → Article 113]"
    cits = main_graph.extract_citations(ans)
    assert cits == ["deadline_calculator", "AI Act Article 99", "AI Act Article 26(2)",
                    "Omnibus Art. 1(40) → Article 113"]
    labels = {"deadline_calculator", "AI Act Article 99", "AI Act Article 26"}  # labels only
    assert main_graph.citation_valid("AI Act Article 26(2)", labels)
    assert not main_graph.citation_valid("AI Act Article 260", labels)


def test_amount_and_date_matching_is_token_exact():
    assert not main_graph.mentions_amount("a cap of €160 million", 60_000_000)
    assert main_graph.mentions_amount("EUR 60 000 000 or", 60_000_000)
    assert not main_graph.mentions_date("from 12 December 2027", "2027-12-02")
    assert main_graph.mentions_date("from 2 December 2027.", "2027-12-02")


def test_fine_cap_pair_must_match_the_evidence():
    evidence = ("3. Non-compliance with Article 5 shall be subject to fines of up to "
                "EUR 35 000 000 or, if the offender is an undertaking, up to 7 % of its turnover. "
                "4. ... up to EUR 15 000 000 or, if the offender is an undertaking, up to 3 %")
    known = main_graph.cap_pairs(evidence)
    assert known == {(35_000_000, 7.0), (15_000_000, 3.0)}
    wrong = "The maximum fine is **EUR 35,000,000** or **3% of total worldwide turnover**."
    assert main_graph.cap_pairs(wrong) - known == {(35_000_000, 3.0)}
    right = "up to €35 million or 7% of worldwide turnover"
    assert main_graph.cap_pairs(right) <= known


def test_citation_paragraph_must_exist_in_the_evidence():
    labels = {"AI Act Article 26": "1. Deployers shall ...\n2. Deployers shall assign ..."}
    assert main_graph.citation_valid("AI Act Article 26(2)", labels)
    assert not main_graph.citation_valid("AI Act Article 26(9)", labels)
    assert not main_graph.citation_valid("AI Act Article 26 and more", labels)


def test_planner_invented_turnover_is_not_used():
    q = "What is the maximum fine for a prohibited practice?"
    st = Subtask(kind="fine", violation_type="prohibited_practice",
                 annual_turnover_eur=1e9, company_size="large")
    # no turnover in the question: no computed figure, but the exact tier overview
    out = main_graph.validate_plan([st], q, 4)
    assert [o.kind for o in out] == ["fine", "search"]
    assert out[0].annual_turnover_eur is None and out[0].violation_type is None
    q2 = "Our worldwide turnover is EUR 40,000,000. Maximum fine for a prohibited practice?"
    st2 = Subtask(kind="fine", violation_type="prohibited_practice",
                  annual_turnover_eur=40_000_000, company_size="large")
    assert main_graph.validate_plan([st2], q2, 4)[0].kind == "fine"


def test_zero_turnover_is_kept():
    st = Subtask(kind="fine", violation_type="operator_obligation", annual_turnover_eur=0.0,
                 company_size="sme")
    assert main_graph.validate_plan([st], "turnover of 0 EUR", 4)[0].annual_turnover_eur == 0.0


def test_subtask_identity_uses_arguments():
    a = Subtask(kind="fine", query="maximum fine", violation_type="prohibited_practice",
                annual_turnover_eur=1e9, company_size="large")
    b = a.model_copy(update={"annual_turnover_eur": 2e9})
    assert main_graph.subtask_key(a) != main_graph.subtask_key(b)


async def test_verifier_does_not_accept_with_missing_evidence(monkeypatch):
    from aiact.graph.state import Verdict

    class Judge:
        async def structured(self, *a, **k):
            return Verdict(grounded=True, missing_evidence="the fine part is not covered")

    monkeypatch.setattr(main_graph, "get_llm", lambda: Judge())
    state = {"question": "q", "answer": "Annex III applies [AI Act Annex III(4)].",
             "citations": ["AI Act Annex III(4)"], "round": 0,
             "results": [{"id": 0, "kind": "search", "query": "q", "output": {"passages": [
                 {"id": "x", "citation": "AI Act Annex III(4)", "title": "", "doc_type": "annex",
                  "text": "4. Employment"}]}}]}
    out = await main_graph.verifier(state)
    assert out["verdict"]["action"] == "replan"
    assert out["verdict"]["invalid_citations"] == []


def test_deadline_kinds_use_the_right_verb():
    from datetime import date

    from aiact.tools.deadlines import compute_deadline
    legacy = compute_deadline("transparency_watermarking_legacy", date(2026, 12, 8))
    assert "must comply by 2 December 2026" in legacy["explanation"]
    assert legacy["kind"] == "compliance_deadline"
    hr = compute_deadline("high_risk_annex_iii", date(2026, 12, 8))
    assert "except Art. 6(5)" in hr["note"] and "applies from 2 December 2027" in hr["explanation"]


def test_none_like_verifier_fields_are_blank():
    for v in ("None", "none", "0", "[]", "", " N/A. ", "null"):
        assert main_graph._blank_if_none(v) == ""
    assert main_graph._blank_if_none("the fine part") == "the fine part"
    # Run 9, q01: an empty answer with an explanation caused a pointless replan
    for v in ("None. All claims regarding dates are supported by the evidence.",
              "N/A - everything is covered", "No missing evidence.", "Nothing missing"):
        assert main_graph._blank_if_none(v) == "", v
    for v in ("None of the evidence states the 7% cap.", "No evidence for the SMC rule",
              "None. However the cited provision does not support the date.",
              "N/A - but the SMC rule is missing",
              "Nothing in the evidence covers Article 27"):
        assert main_graph._blank_if_none(v) == v, v


async def test_verifier_accepts_when_model_writes_none(monkeypatch):
    from aiact.graph.state import Verdict

    class Judge:
        async def structured(self, *a, **k):
            return Verdict(grounded=True, missing_evidence="None")

    monkeypatch.setattr(main_graph, "get_llm", lambda: Judge())
    state = {"question": "Max fine for an SME with €40m turnover for a prohibited practice?",
             "answer": "For an SME with €40m turnover, 7% is €2.8m [fine_calculator].",
             "citations": ["fine_calculator"], "round": 0,
             "results": [{"id": 0, "kind": "fine", "query": "f", "output": {
                 "max_fine_eur": 2_800_000, "explanation":
                 "the cap is EUR 35,000,000 or 7% of turnover (EUR 2,800,000), whichever is lower"}}]}
    out = await main_graph.verifier(state)
    assert out["verdict"]["action"] == "accept", out["verdict"]


def test_turnover_is_the_amount_tied_to_turnover_wording():
    p = main_graph.parse_turnover
    assert p("a €15m fine at €2bn turnover") == 2e9  # the fine is not the turnover
    assert p("€2bn turnover and a €15m fine") == 2e9
    assert p("annual turnover of EUR 300 million") == 3e8
    assert p("turnover €2bn, last year €1.5bn turnover") is None  # ambiguous: don't guess
    assert p("We had a €5m fine last year") is None
    stated = main_graph.turnover_stated
    assert not stated("Article 26 applies", 2_000_000)  # the '2' of an article number
    assert stated("at €2bn turnover", 2e9) and stated("turnover 2,000,000,000 EUR", 2e9)


async def test_fine_without_size_states_the_assumption():
    from aiact.graph.state import Subtask

    out = await main_graph.run_subtask({
        "question": "What is our maximum fine at €2bn turnover for breaching Article 26?",
        "today": "2026-12-08", "round": 0, "id": 0,
        "subtask": Subtask(kind="fine", violation_type="operator_obligation",
                           annual_turnover_eur=2e9).model_dump()}, {})
    o = out["results"][0]["output"]
    assert o["max_fine_eur"] == 60_000_000 and "does not state the company size" in o["assumption"]
    assert "EUR 15,000,000" in o["assumption"]  # SME: the lower of 15m and 3% of 2bn


def test_cut_off_answer_ends_at_a_complete_sentence():
    from aiact.llm import cut_to_last_sentence

    text = "- Point one is complete. [AI Act Article 6]\n- Point two is also complete.\n- Point thr"
    assert cut_to_last_sentence(text).endswith("also complete.")
