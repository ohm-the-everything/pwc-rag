"""Graph paths with the dummy LLM and an in-memory fake store (no index, no model)."""

import pytest

from aiact.config import get_settings
from aiact.evidence import citation_valid, extract_citations
from aiact.graph import main_graph, nodes, planning, prompts, rag_subgraph, verification
from aiact.graph.state import Subtask
from aiact.grounding import cap_pairs, mentions_amount, mentions_date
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

    def provision_chunks(self, source, provision, limit=24):
        return []


@pytest.fixture(autouse=True)
def fake_store(monkeypatch):
    monkeypatch.setattr(rag_subgraph, "get_store", lambda: FakeStore())
    monkeypatch.setattr(nodes, "get_store", lambda: FakeStore())
    monkeypatch.setattr(verification, "get_store", lambda: FakeStore())


async def test_full_path_multi_part_question():
    q = "We sell a CV-screening tool. Is it high-risk, from when must we comply, and what is our maximum fine at €2bn turnover?"
    out = await main_graph.graph.ainvoke({"question": q, "today": "2026-12-08"})
    kinds = sorted(r["kind"] for r in out["results"])
    assert kinds == ["deadline", "fine", "search"]
    nodes = [e["node"] for e in out["trace"]]
    for n in ("guard", "planner", "run_subtask", "retrieve", "rerank", "link_amendments",
              "grade", "complete_evidence", "synthesizer", "verifier"):
        assert n in nodes
    search = next(r for r in out["results"] if r["kind"] == "search")
    assert any(p.get("linked") for p in search["output"]["passages"])  # amendment joined
    assert out["claims"] == []
    assert "60,000,000" in out["answer"] and out["verdict"]["action"] == "accept"


async def test_out_of_scope_is_refused():
    out = await main_graph.graph.ainvoke({"question": "What is the best pizza in Budapest?"})
    assert out["in_scope"] is False and "only help" in out["answer"]
    assert [e["node"] for e in out["trace"]] == ["guard", "refuse"]


def test_plan_validation_repairs_tool_calls():
    from aiact.graph.state import Plan

    partial = Plan.model_validate({"subtasks": [{"kind": "fine"}, {"kind": "deadline", "obligation": "unknown"},
                                               {"kind": "search", "query": "basis"}]})
    assert [s.kind for s in planning.validate_plan(partial.to_subtasks(), "max fine?", 4)] == [
        "fine", "search", "search"]
    fixed = planning.validate_plan(
        [Subtask(kind="fine", query="fine", violation_type="operator_obligation", company_size="sme"),
         Subtask(kind="deadline", query="when", obligation=None),
         Subtask(kind="search", query="x"), Subtask(kind="search", query="X")],
        "max fine at €2bn turnover?", 4)
    assert fixed[0].kind == "fine" and fixed[0].annual_turnover_eur == 2e9
    assert fixed[0].company_size == "large"
    assert fixed[1].kind == "search"  # deadline without obligation -> search
    assert len(fixed) == 3  # duplicate search dropped
    short = planning.validate_plan([Subtask(kind="search", query="basis"), fixed[0]],
                                     "Maximum fine at €2bn turnover?", 1)
    assert short == [fixed[0]]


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


@pytest.mark.parametrize(("question", "planned", "expected"), [
    ("Maximum fine for a prohibited system at €40m turnover?", "Article 99 fines SME turnover",
     "Article 99 fines SME turnover"),
    ("Does the Digital Omnibus extend this reduction?", "Article 99(2) SME definition",
     "Article 99(2) SME definition Digital Omnibus amendment"),
])
async def test_rerank_preserves_subtask_focus_and_named_amendment(monkeypatch, question, planned, expected):
    seen = []

    class RecordingStore(FakeStore):
        def rerank(self, query, passages, k=None):
            seen.append(query)
            return super().rerank(query, passages, k)

    monkeypatch.setattr(rag_subgraph, "get_store", RecordingStore)
    await rag_subgraph.rag_graph.ainvoke({"question": question, "query": planned})
    assert seen == [expected]


def test_citation_parsing_and_validation():
    ans = "x [deadline_calculator, AI Act Article 99] y [AI Act Article 26(2)] [Omnibus Art. 1(40) → Article 113]"
    cits = extract_citations(ans)
    long_group = ", ".join(f"AI Act Article {i}" for i in range(10))
    assert extract_citations(f"[{long_group}]") == long_group.split(", ")
    assert cits == ["deadline_calculator", "AI Act Article 99", "AI Act Article 26(2)",
                    "Omnibus Art. 1(40) → Article 113"]
    labels = {"deadline_calculator", "AI Act Article 99", "AI Act Article 26"}  # labels only
    assert citation_valid("AI Act Article 26(2)", labels)
    assert not citation_valid("AI Act Article 260", labels)


def test_amount_and_date_matching_is_token_exact():
    assert mentions_amount("€2.8 million", 2_800_000)
    assert not mentions_amount("a cap of €160 million", 60_000_000)
    assert mentions_amount("EUR 60 000 000 or", 60_000_000)
    assert not mentions_date("from 12 December 2027", "2027-12-02")
    assert mentions_date("from 2 December 2027.", "2027-12-02")


def test_fine_cap_pair_must_match_the_evidence():
    evidence = ("3. Non-compliance with Article 5 shall be subject to fines of up to "
                "EUR 35 000 000 or, if the offender is an undertaking, up to 7 % of its turnover. "
                "4. ... up to EUR 15 000 000 or, if the offender is an undertaking, up to 3 %")
    known = cap_pairs(evidence)
    assert known == {(35_000_000, 7.0), (15_000_000, 3.0)}
    wrong = "The maximum fine is **EUR 35,000,000** or **3% of total worldwide turnover**."
    assert cap_pairs(wrong) - known == {(35_000_000, 3.0)}
    right = "up to €35 million or 7% of worldwide turnover"
    assert cap_pairs(right) <= known


def test_separate_lists_of_caps_and_rates_do_not_create_a_cap_pair():
    text = "the fixed amounts (EUR 15M/EUR 7.5M) and the percentage of turnover (3%/1%)"
    assert not cap_pairs(text)
    assert cap_pairs("EUR 7.5M or 3%") == {(7_500_000, 3.0)}


def test_citation_paragraph_must_exist_in_the_evidence():
    labels = {"AI Act Article 26": "1. Deployers shall ...\n2. Deployers shall assign ..."}
    assert citation_valid("AI Act Article 26(2)", labels)
    assert not citation_valid("AI Act Article 26(9)", labels)
    assert not citation_valid("AI Act Article 26 and more", labels)


def test_writer_requires_visible_markers_and_tool_labels():
    writer = " ".join(prompts.SYNTHESIZER.split())
    assert "only if its marker appears in that passage" in writer
    assert "only if its label appears in the current evidence" in writer
    assert "[fine_calculator]" not in writer and "[deadline_calculator]" not in writer


def test_planner_annex_i_product_and_safety_conditions():
    planner = " ".join(prompts.PLANNER.lower().split())
    assert "article 6(1)" in planner
    assert "itself" in planner and "product" in planner
    assert "safety component" in planner
    assert "third-party" in planner and "conformity assessment" in planner
    assert "health and safety" in planner


def test_planner_invented_turnover_is_not_used():
    q = "What is the maximum fine for a prohibited practice?"
    st = Subtask(kind="fine", violation_type="prohibited_practice",
                 annual_turnover_eur=1e9, company_size="large")
    # no turnover in the question: no computed figure, but the exact tier overview
    out = planning.validate_plan([st], q, 4)
    assert [o.kind for o in out] == ["fine", "search"]
    assert out[0].annual_turnover_eur is None and out[0].violation_type is None
    q2 = "Our worldwide turnover is EUR 40,000,000. Maximum fine for a prohibited practice?"
    st2 = Subtask(kind="fine", violation_type="prohibited_practice",
                  annual_turnover_eur=40_000_000, company_size="large")
    assert planning.validate_plan([st2], q2, 4)[0].annual_turnover_eur == 40_000_000
    assert planning.validate_plan([st], "Compare €1bn turnover and €2bn turnover", 4)[0].violation_type is None


async def test_replan_searches_the_question_and_gap_without_repeating_successful_tools(monkeypatch):
    from aiact.graph.state import Verdict
    from aiact.llm import DummyLLM

    class MissingEvidence(DummyLLM):
        checks = 0

        async def _structured(self, system, user, schema, ctx):
            if schema is Verdict:
                self.checks += 1
                return Verdict(grounded=True, missing_evidence="Article 6 classification"
                               if self.checks == 1 else "")
            return await super()._structured(system, user, schema, ctx)

    llm = MissingEvidence()
    monkeypatch.setattr(nodes, "get_llm", lambda: llm)
    out = await main_graph.graph.ainvoke({"question": "What fine for an SME at €0 turnover?"})
    assert [r["kind"] for r in sorted(out["results"], key=lambda r: r["id"])] == ["search", "fine", "search"]
    assert next(r for r in out["results"] if r["kind"] == "fine")["output"]["max_fine_eur"] == 0
    # the planner re-proposed only done work, and the question was already searched:
    # search with the question plus the gap (not the gap's prose alone)
    assert out["plan"][0]["query"] == "What fine for an SME at €0 turnover? Article 6 classification"
    assert out["verdict"]["action"] == "accept" and out["round"] == 1


async def test_problems_found_with_missing_evidence_reach_the_rewrite_after_replan(monkeypatch):
    from aiact.graph.state import Verdict
    from aiact.llm import DummyLLM

    class Both(DummyLLM):
        checks = 0
        writer_prompts: list[str] = []

        async def _structured(self, system, user, schema, ctx):
            if schema is Verdict:
                self.checks += 1
                if self.checks == 1:
                    return Verdict(grounded=False, missing_evidence="Article 6 classification",
                                   unsupported_claims=["the fine stated is not the Article 99 tier"])
                return Verdict(grounded=True)
            return await super()._structured(system, user, schema, ctx)

        async def text(self, system, user, ctx=None):
            self.writer_prompts.append(user)
            return await super().text(system, user, ctx)

    llm = Both()
    monkeypatch.setattr(nodes, "get_llm", lambda: llm)
    out = await main_graph.graph.ainvoke({"question": "What fine for an SME at €0 turnover?"})
    assert out["round"] == 1 and len(llm.writer_prompts) == 2
    assert "Article 99 tier" not in llm.writer_prompts[0]
    assert "the fine stated is not the Article 99 tier" in llm.writer_prompts[1]


async def test_verifier_distinguishes_empty_findings_from_missing_evidence(monkeypatch):
    from aiact.graph.state import Verdict

    class Judge:
        async def structured(self, *args, **kwargs):
            return Verdict(grounded=True, missing_evidence=finding)

    monkeypatch.setattr(nodes, "get_llm", Judge)
    state = {"question": "How are systems classified?", "answer": "Classification [AI Act Article 6].",
             "citations": ["AI Act Article 6"], "results": [
                 {"id": 0, "kind": "search", "output": {"passages": [
                     {"id": "p", "citation": "AI Act Article 6", "doc_type": "article",
                      "text": "1. Classification."}]}}]}
    for finding, action in [
        (" N/A. ", "accept"), ("[]", "accept"), ("None. All claims are supported.", "accept"),
        ("None of the evidence states the cap.", "replan"), ("N/A - but the SMC rule is missing", "replan"),
    ]:
        out = await nodes.verifier(state)
        assert out["verdict"]["action"] == action, finding


def test_turnover_is_the_amount_tied_to_turnover_wording():
    p = planning.parse_turnover
    assert p("a €15m fine at €2bn turnover") == 2e9  # the fine is not the turnover
    assert p("€2bn turnover and a €15m fine") == 2e9
    assert p("annual turnover of EUR 300 million") == 3e8
    assert p("Revenue in the preceding financial year totalled €40m.", 40e6) == 40e6
    assert p("turnover €2bn, last year €1.5bn turnover") is None  # ambiguous: don't guess
    assert p("We had a €5m fine last year") is None
    assert p("Is Article 26 turnover related?") is None
    assert p("turnover 2,000,000,000 EUR") == 2e9
    assert p("turnover of €1.234.567,89") == 1234567.89
    assert p("A **fine** of €15m.\n\nOur turnover is EUR 18.5 million.") == 18_500_000


async def test_fine_without_size_states_the_assumption():
    out = await nodes.run_subtask({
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

async def test_gpai_fine_without_size_keeps_article_101_rule():
    out = await nodes.run_subtask({
        "question": "Maximum GPAI fine at €10m turnover?", "today": "2026-12-08", "round": 0, "id": 0,
        "subtask": Subtask(kind="fine", violation_type="gpai_provider", annual_turnover_eur=1e7).model_dump()}, {})
    result = out["results"][0]["output"]
    assert result["rule"] == "higher" and "no SME/SMC reduction" in result["assumption"]
    assert "99(6)" not in result["explanation"]


@pytest.mark.parametrize(('description', 'size', 'amount'), [
    ('We are an SME', 'sme', 300000),
    ('We qualify as an SMC', 'smc', 300000),
    ('Our small company', 'sme', 300000),
    ('Our large group', 'large', 15000000),
])
async def test_size_survives_missing_planner_argument(description, size, amount):
    from aiact.graph.state import Subtask
    question = f'{description} has EUR 10m turnover. Maximum fine for provider duties?'
    st = planning.validate_plan([Subtask(kind='fine', violation_type='operator_obligation')], question, 4)[0]
    assert st.company_size == size
    result = await nodes.run_subtask({'question': question, 'today': '2026-12-08',
        'id': 0, 'round': 0, 'subtask': st.model_dump()}, {})
    assert result['results'][0]['output']['max_fine_eur'] == amount


@pytest.mark.parametrize('description', ['large language model', 'small dataset', 'big model'])
async def test_model_size_is_not_company_size(description):
    from aiact.graph.state import Subtask
    question = f'We build a {description}; turnover EUR 10m. Maximum provider fine?'
    assert not planning.size_stated(question)
    st = planning.validate_plan([Subtask(kind='fine', violation_type='operator_obligation',
        company_size='sme')], question, 4)[0]
    result = await nodes.run_subtask({'question': question, 'today': '2026-12-08',
        'id': 0, 'round': 0, 'subtask': st.model_dump()}, {})
    assumption = result['results'][0]['output']['assumption']
    assert 'SME' in assumption and 'SMC' in assumption and '99(6a)' in assumption


async def test_empty_evidence_replans_then_abstains(monkeypatch):
    monkeypatch.setattr(get_settings(), 'max_revisions', 1)
    state = {'question': 'What obligations apply?', 'answer': 'An unsupported assertion.',
             'results': [], 'citations': [], 'round': 0}
    first = await nodes.verifier(state)
    assert first['verdict']['action'] == 'replan'
    assert 'no evidence' in first['verdict']['missing_evidence']
    final = await nodes.verifier({**state, 'round': 1})
    assert final['verdict']['action'] == 'give_up'
    assert 'unsupported assertion' not in final['answer']
    assert final['citations'] == []


async def test_linked_amendment_budget_follows_parent_retrieval_rank(monkeypatch):
    from aiact.evidence import build_evidence
    class Store(FakeStore):
        def amendments_for(self, refs):
            return [_p(f'low {i}', 'Amendment 38', 'lower priority', 0, 'omnibus',
                       'amendment', ['Article 99']) for i in range(4)] + [
                _p('top amendment', 'Amendment 7', 'priority change', 0, 'omnibus',
                   'amendment', ['Article 5'])]
    monkeypatch.setattr(rag_subgraph, 'get_store', Store)
    passages = [_p('top provision', 'Article 5', 'top', 5).to_dict(),
                _p('low provision', 'Article 99', 'lower', 4).to_dict()]
    result = await rag_subgraph.link_amendments({'passages': passages})
    _, labels = build_evidence([{'id': 0, 'kind': 'search', 'output': result}])
    assert 'top amendment' in labels
    assert 'low 3' not in labels


async def test_completion_failure_keeps_the_answer(monkeypatch):
    class Broken(FakeStore):
        def provision_chunks(self, source, provision, limit=24):
            raise RuntimeError("store down")

    monkeypatch.setattr(nodes, "get_store", lambda: Broken())
    q = "What does Article 6 say about high-risk classification?"
    out = await main_graph.graph.ainvoke({"question": q, "today": "2026-12-08"})
    event = next(e for e in out["trace"] if e["node"] == "complete_evidence")
    assert "store down" in event["detail"]["error"]
    assert out["answer"]


@pytest.mark.parametrize("question,expected", [
    ("What are the obligations of importers regarding storage and transport conditions?", True),
    ("Does the AI Act apply to deployers of chatbots?", True),
    ("When does a notified body have to finish a conformity assessment?", True),
    ("How do I fine-tune a Llama model on my own GPU?", False),
    ("How do I deploy an AI system on Kubernetes?", False),
    ("Under the GDPR alone, how long do we have to answer a customer's request?", False),
])
def test_guard_act_terms(question, expected):
    assert planning.names_act_terms(question) is expected


def test_question_search_added_once_and_within_limit():
    q = "When must AI regulatory sandboxes be operational?"
    plan = [Subtask(kind="search", query="Article 113 sandboxes")]
    out = planning.add_question_search(plan, q, 4)
    assert [t.query for t in out] == ["Article 113 sandboxes", q]
    assert planning.add_question_search(out, q, 4) == out  # no duplicate
    full = [Subtask(kind="search", query=f"Article {i}") for i in range(4)]
    assert planning.add_question_search(full, q, 4) == full  # no room


@pytest.mark.parametrize(("question", "search", "expected"), [
    ("When do high-risk duties start for education admissions?", "Article 6(2)", "high_risk_annex_iii"),
    ("When do Annex III obligations apply?", "classification", "high_risk_annex_iii"),
    ("Do high-risk obligations under Annex III apply from August 2026 or December 2027?",
     "Article 6(2)", "high_risk_annex_iii"),
    ("Does Annex I take effect next year?", "Article 6(1)", "high_risk_annex_i"),
    ("Are the Annex III duties due in 2027?", "Article 6(2)", "high_risk_annex_iii"),
    ("Will high-risk product duties start next year?", "Annex I", "high_risk_annex_i"),
    ("Which date for high-risk products under Annex I?", "Article 6(1)", "high_risk_annex_i"),
    ("When does the Act generally apply?", "Annex III", "general_application"),
    ("When does the Act apply generally, including high-risk systems?", "Annex III", "general_application"),
    ("What is the general application date for Annex I?", "Article 6(1)", "general_application"),
    ("Our general-purpose model powers an Annex III high-risk system. When do its duties apply?",
     "Article 6(2)", "high_risk_annex_iii"),
    ("If we integrate general-purpose AI into an Annex III system, when must we comply?",
     "Article 6(2)", "high_risk_annex_iii"),
    ("Can you tell me when high-risk duties start?", "Annex III", "high_risk_annex_iii"),
    ("Which risk category and start date apply to our system?", "Article 6(2)", "high_risk_annex_iii"),
    ("Is our Article 50 chatbot high-risk, and when do its duties apply?", "Annex III", "general_application"),
    ("Does an Art. 50 chatbot count as high risk? When must we comply?", "Annex III", "general_application"),
    ("Is our chatbot covered by Annex III, and when must we comply?", "Article 6(2)", "general_application"),
    ("Is our Article 50 chatbot covered by Article 6(2), and when must we comply?",
     "Annex III", "general_application"),
    ("Does Art. 6(1) apply to our device and when do duties start?", "Annex I", "general_application"),
    ("Are Annex III rules applicable to our chatbot, and when do they start?",
     "Annex III", "general_application"),
    ("Is our chatbot covered by Article 6(2) of Regulation 2024/1689?", "Annex III", "general_application"),
    ("Do non-high-risk duties start in 2026?", "Annex III", "general_application"),
    ("Can you tell us whether this system is high risk and when to comply?",
     "Article 6(2)", "general_application"),
    ("When do high-risk duties apply?", "Annex I and Annex III", "general_application"),
])
def test_deadline_uses_specific_high_risk_route(question, search, expected):
    plan = planning.validate_plan([Subtask(kind="deadline", obligation="general_application"),
                                    Subtask(kind="search", query=search)], question, 4)
    assert plan[0].obligation == expected


@pytest.mark.parametrize(("breach", "tier"), [
    ("Misleading data sent at a national competent authority's request", "incorrect_information"),
    ("Incomplete information in reply to a notified body's request", "incorrect_information"),
    ("We gave a notified body incomplete information in response to its request", "incorrect_information"),
    ("We supplied incorrect information to a notifying authority at its request", "incorrect_information"),
    ("We provided a market surveillance authority with incorrect information in reply to its request",
     "incorrect_information"),
    ("An SME sent misleading figures in reply to its national competent authority’s information request",
     "incorrect_information"),
    ("We responded to a notifying authority's request with false information", "incorrect_information"),
    ("In reply to a request from the market surveillance authority, we sent misleading data",
     "incorrect_information"),
    ("In reply to a request from a market surveillance authority, an SME with EUR 18 million turnover "
     "supplied incorrect information", "incorrect_information"),
    ("The market surveillance authority requested logs and we provided false information",
     "incorrect_information"),
    ("The notifying authority requested logs and we provided false information to the authority",
     "incorrect_information"),
    ("In reply to a notified body's request we sent misleading figures to them", "incorrect_information"),
    ("In reply to a notified body's request we sent misleading figures to customers", "operator_obligation"),
    ("The notifying authority requested logs and we provided false information to a customer",
     "operator_obligation"),
    ("Our system produced incorrect data and a national competent authority requested logs",
     "operator_obligation"),
    ("We sent customers misleading figures. A notifying authority requested logs", "operator_obligation"),
    ("We gave a notified body incomplete information without a request", "operator_obligation"),
    ("We gave a notified body incomplete information in response to a request from a customer",
     "operator_obligation"),
    ("A notified body breached its own independence duties", "operator_obligation"),
    ("Incomplete information supplied to customers", "operator_obligation"),
])
def test_information_infringement_is_distinct_from_operator_duties(breach, tier):
    question = f"{breach}. What is the maximum fine for an SME with EUR 18m turnover?"
    step = Subtask(kind="fine", violation_type="operator_obligation")
    (fixed,) = planning.validate_plan([step], question, 4)
    assert fixed.violation_type == tier and tier in fixed.query
    assert fixed.annual_turnover_eur == 18_000_000 and fixed.company_size == "sme"


@pytest.mark.parametrize(("amount", "turnover", "target"), [
    ("EUR 18.5 million", 18_500_000, "it"),
    ("€18,000,000", 18_000_000, "the market surveillance authority"),
])
def test_authority_reply_with_turnover_in_subject(amount, turnover, target):
    question = ("In reply to a request from a market surveillance authority, "
                f"an SME with {amount} turnover supplied incorrect information to {target}. "
                "What is the maximum fine?")
    step = Subtask(kind="fine", violation_type="operator_obligation")
    (fixed,) = planning.validate_plan([step], question, 4)
    assert fixed.violation_type == "incorrect_information"
    assert fixed.annual_turnover_eur == turnover and fixed.company_size == "sme"


@pytest.fixture(scope="module")
def article_99():
    from aiact.ingest.parse import load_corpus

    chunks = {c.id: c.to_payload() for c in load_corpus(get_settings().raw_dir)}
    return [chunks[f"ai_act:article-99:{i}"] for i in (0, 1)]


async def _fine_state(question, article_99, answer):
    planned = Subtask(kind="fine", violation_type="operator_obligation", annual_turnover_eur=90e6)
    (step,) = planning.validate_plan([planned], question, 4)
    state = {"question": question, "today": "2026-12-08", "round": 0}
    out = await nodes.run_subtask({**state, "id": 0, "subtask": step.model_dump()}, {})
    search = {"id": 1, "kind": "search", "output": {"passages": article_99}}
    return {**state, "results": [*out["results"], search], "answer": answer,
            "citations": extract_citations(answer)}


async def test_draft_paragraph_cannot_authorise_an_invented_figure(article_99):
    from aiact.evidence import answer_body

    state = await _fine_state(
        "We breached Article 26. Our turnover is €90m. Maximum fine?", article_99,
        "The maximum is EUR 7,500,000 [AI Act Article 99(5)]. For an SME it is EUR 900,000.")
    verdict = (await nodes.verifier(state))["verdict"]
    assert not verdict["invalid_citations"]  # paragraph 5 really is in the same chunk as 4
    assert verdict["action"] == "repair"
    assert "EUR 900,000" in verdict["ungrounded_figures"]
    assert "fine amount EUR 15,000,000 not stated" in verdict["code_problems"]
    failed = await nodes.verifier({**state, "round": 1})
    assert "900,000" not in answer_body(failed["answer"])


@pytest.mark.parametrize("contrast_in_question", [False, True])
async def test_contrasting_a_paragraph_does_not_change_the_fine(article_99, contrast_in_question):
    question = "What is the fine for violating Article 26 at €90m turnover?"
    answer = "The maximum is EUR 15,000,000 [fine_calculator]."
    contrast = " Article 99(3) does not apply."
    state = await _fine_state(question + (contrast if contrast_in_question else ""), article_99,
                              answer + ("" if contrast_in_question else contrast))
    assert (await nodes.verifier(state))["verdict"]["action"] == "accept"


async def test_information_reply_grounds_conditional_maximum_in_saved_results(article_99):
    from aiact.evidence import answer_body, build_evidence
    from aiact.scoring import score_row

    question = ("We gave a notified body incomplete information in response to its request. "
                "Our worldwide sales last financial year were €90m. What is our ceiling?")
    answer = ("For a large company the cap is €7.5m [AI Act Article 99(5)]. "
              "For an SME it is EUR 900,000 [fine_calculator].")
    state = await _fine_state(question, article_99, answer)
    assert state["results"][0]["args"]["violation_type"] == "incorrect_information"
    assert (await nodes.verifier(state))["verdict"]["action"] == "accept"
    _, labels = build_evidence(state["results"])
    q = {"question": question, "in_scope": True, "facts": [["eur:900000"]],
         "expected_refs": ["AI Act Article 99"], "tools": []}
    row = score_row(q, answer, state["citations"], [], labels, True, state["results"], state["today"])
    assert row["ungrounded_figures"] == [] and row["invalid_citations"] == []
    failed = await nodes.verifier({**state, "round": 1,
                                        "answer": answer + " An extra fee is EUR 123,456."})
    assert failed["verdict"]["removed_figures"] == ["EUR 123,456"]
    assert "900,000" in answer_body(failed["answer"])


@pytest.mark.parametrize("completion", [False, True])
@pytest.mark.parametrize("first_amount", ["1,200,000", "400,000"])
async def test_replanned_fine_replaces_stale_calculation_before_writing(
        monkeypatch, article_99, completion, first_amount):
    from aiact.evidence import build_evidence
    from aiact.graph.state import FineStep, Plan, Verdict
    from aiact.llm import DummyLLM

    class Replanning(DummyLLM):
        prompts = []

        async def _structured(self, system, user, schema, ctx):
            if schema is Plan:
                tier = "incorrect_information" if self.prompts else "operator_obligation"
                return Plan(subtasks=[FineStep(kind="fine", violation_type=tier)])
            if schema is Verdict and len(self.prompts) == 1:
                return Verdict(grounded=False, missing_evidence="Recheck the applicable fine.")
            return await super()._structured(system, user, schema, ctx)

        async def text(self, system, user, ctx=None):
            self.prompts.append(user)
            if len(self.prompts) == 1:
                return f"EUR {first_amount} [AI Act Article 99(4)]."
            return "EUR 400,000 [AI Act Article 99(5)]."

    async def search(*args):
        return {"relevant": article_99}

    writer = Replanning()
    monkeypatch.setattr(nodes, "get_llm", lambda: writer)
    monkeypatch.setattr(nodes.rag_graph, "ainvoke", search)
    monkeypatch.setattr(get_settings(), "complete_evidence", completion)
    state = await main_graph.graph.ainvoke({"question": "SME with €40m turnover. What is the maximum fine?"})
    assert state["round"] == 1 and state["verdict"]["action"] == "accept"
    (fine,) = [r for r in state["results"] if r["kind"] == "fine"]
    assert fine["round"] == 1 and fine["output"]["max_fine_eur"] == 400_000
    evidence, labels = build_evidence(state["results"])
    assert "EUR 400,000" in labels["fine_calculator"] and "1,200,000" not in evidence
    if first_amount == "400,000":
        first = next(e["detail"] for e in state["trace"] if e["node"] == "verifier")
        assert first["ungrounded_figures"] == ["EUR 400,000"]
        assert "fine amount EUR 1,200,000 not stated" in first["code_problems"]
        assert "1,200,000" not in writer.prompts[1]
        assert "fact checker" not in writer.prompts[1]
    assert writer.prompts[1].endswith(evidence)


async def test_parallel_fines_are_both_required(article_99):
    state = await _fine_state("SME with €90m turnover. What is the fine?", article_99,
                              "EUR 900,000 [fine_calculator].")
    extra = await nodes.run_subtask({**state, "id": 2, "subtask": Subtask(
        kind="fine", violation_type="incorrect_information", annual_turnover_eur=90e6,
        company_size="sme").model_dump()}, {})
    state["results"].extend(extra["results"])
    assert nodes._current_results(state["results"]) == state["results"]
    out = await nodes.verifier(state)
    assert "fine amount EUR 2,700,000 not stated" in out["verdict"]["code_problems"]


@pytest.mark.parametrize(("grounded", "missing", "rnd", "action"), [
    (True, "", 9, "accept"),
    (False, "the SMC rule", 1, "give_up"),  # the budget is checked before the kind of problem
    (False, "the SMC rule", 0, "replan"),
    (False, "  ", 0, "repair"),
])
def test_decide_action(grounded, missing, rnd, action):
    assert verification.decide_action(grounded, missing, rnd, max_revisions=1) == action


def test_code_problems_overrule_a_positive_verdict():
    from aiact.graph.state import Verdict

    labels = {"AI Act Article 6": "1. Classification."}
    checks = verification.check_answer(
        "It costs EUR 5 million [AI Act Article 7].", ["AI Act Article 7"], [],
        "1. Classification.", labels, [], "How are systems classified?", "2026-12-08")
    assert checks.invalid_citations == ["AI Act Article 7"]
    assert len(checks.ungrounded) == 1 and len(checks.problems) == 2
    for verdict in (Verdict(grounded=True), None):  # None: the model gave no usable verdict
        v = verification.merge_verdict(verdict, checks, [], labels)
        assert not v["grounded"] and v["code_problems"] == checks.problems
        assert v["llm_checked"] is (verdict is not None)


def test_no_evidence_asks_for_a_new_plan():
    checks = verification.check_answer("No idea.", [], [], "", {}, [], "What applies?", "2026-12-08")
    v = verification.merge_verdict(None, checks, [], {})
    assert verification.decide_action(v["grounded"], v["missing_evidence"], 0, 1) == "replan"
