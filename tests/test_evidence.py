from aiact.evidence import build_evidence, citation_valid


def test_citation_points_must_start_a_line_in_the_cited_evidence():
    labels = {
        "AI Act Article 16": "Providers shall:\n(c) keep records under point (d).",
        "AI Act Annex III(3)": "3. Education:\n  (a) admissions",
        "AI Act Article 5(1)(h)": "(i) first\n(ii) second",
        "AI Act Article 99": "5. Penalties",
    }
    for cited in ("AI Act Article 16(c)", "AI Act Annex III(3)(a)", "AI Act Article 5(1)(h)(ii)"):
        assert citation_valid(cited, set(labels))
        assert citation_valid(cited, labels)
    assert not citation_valid("AI Act Article 16(d)", labels)  # inline reference
    assert not citation_valid("AI Act Annex III(3)(c)", labels)  # different label
    assert not citation_valid("AI Act Article 5(1)(h)(iii)", labels)
    for evidence in (set(labels), labels):
        assert not citation_valid("AI Act Article 99 (Penalties) 5", evidence)
        assert not citation_valid("AI Act Article 99(penalties)", evidence)


def test_citation_points_in_parsed_articles_and_amendments():
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    labels = {}
    for chunk in load_corpus(get_settings().raw_dir):
        labels[chunk.citation] = labels.get(chunk.citation, "") + "\n" + chunk.text
    for cited in (
        "Omnibus Art. 1(7) → Article 5(ba)",
        "Omnibus Art. 1(38) → Article 99(da)",
        "Omnibus Art. 1(38) → Article 99(6a)",
        "AI Act Article 3(41)",
        "Omnibus Art. 1(4) → Article 3(14a)",
    ):
        assert citation_valid(cited, set(labels))
        assert citation_valid(cited, labels)


def test_citation_refinements_reject_words_and_malformed_roman_numerals():
    labels = {"AI Act Article 5"}
    assert citation_valid("AI Act Article 5(1)(h)(xviii)", labels)
    for suffix in ("(civil)", "(mild)", "(iiii)", "(1)(civil)"):
        assert not citation_valid("AI Act Article 5" + suffix, labels)


def test_evidence_keeps_display_and_citable_text_in_subtask_order():
    base = {"id": "a", "citation": "Article A", "title": "Scope", "text": "first",
            "doc_type": "article", "weak": True}
    amendment = {**base, "id": "b", "title": "Amending title", "text": "second",
                 "doc_type": "amendment", "linked": True, "weak": False}
    results = [
        {"id": 3, "kind": "fine", "output": {"explanation": "new cap"}},
        {"id": 1, "kind": "search", "output": {"passages": [amendment, base, base]}},
        {"id": 0, "kind": "search", "query": "prior rules", "error": "unavailable"},
        {"id": 2, "kind": "fine", "output": {"cap_eur": 25}},
    ]
    text, labels = build_evidence(results)
    assert text.split("\n\n") == [
        "(subtask 'prior rules' failed: unavailable)",
        "[Article A] (Scope) (low relevance)\nfirst", "[Article A]\nsecond",
        '[fine_calculator] {"cap_eur": 25}', "[fine_calculator] new cap",
    ]
    assert labels == {"Article A": "\nfirst\nsecond",
                      "fine_calculator": '\n{"cap_eur": 25}\nnew cap'}


def _passage(i, text='evidence'):
    return {'id': f'chunk:{i}', 'citation': f'Article {i}', 'doc_type': 'article', 'text': text}


def test_writer_receives_configured_passage_count(monkeypatch):
    from aiact.config import get_settings
    monkeypatch.setattr(get_settings(), 'rerank_k', 6)
    passages = [_passage(i) for i in range(6)]
    text, labels = build_evidence([{'id': 0, 'kind': 'search', 'output': {'passages': passages}}])
    assert len(labels) == 6 and 'Article 5' in text


def test_evidence_has_context_budget_and_prefers_latest_round(monkeypatch):
    from aiact.config import get_settings
    monkeypatch.setattr(get_settings(), 'llm_num_ctx', 8192)
    results = [{'id': i, 'round': i // 4, 'kind': 'search', 'output': {'passages': [
        {**_passage(i * 5 + j, 'word ' * 300)} for j in range(5)]}} for i in range(12)]
    text, labels = build_evidence(results)
    assert len(text) <= (8192 - 2 * 2048 - 1536) * 3
    assert 'Article 55' in labels  # highest-ranked evidence from the latest round
    assert 'Article 0' not in labels
    assert all(value.strip() in text for value in labels.values())


def test_near_context_limit_is_logged(caplog):
    from aiact.llm import CallStats, _record
    _record(CallStats('text', 'text', 0, prompt_tokens=8000))
    assert 'context' in caplog.text.lower() and '8000' in caplog.text


def test_evidence_keeps_pair_at_fifth_position(monkeypatch):
    from aiact.config import get_settings
    monkeypatch.setattr(get_settings(), 'rerank_k', 5)
    passages = [_passage(i) for i in range(3)] + [
        _passage(10, 'Conditions:'), _passage(11, '(a) an exception')]
    _, labels = build_evidence([{'id': 0, 'kind': 'search', 'output': {'passages': passages}}])
    assert 'Article 10' in labels and 'Article 11' in labels
    monkeypatch.setattr(get_settings(), 'llm_num_ctx', 5660)  # only 84 evidence characters
    _, labels = build_evidence([{'id': 0, 'kind': 'search', 'output': {'passages': passages}}])
    assert ('Article 10' in labels) == ('Article 11' in labels)


def test_evidence_budget_by_mode_defaults_and_flag(monkeypatch):
    from aiact.config import Settings, get_settings
    from aiact.evidence import evidence_budget_chars

    s = get_settings()
    assert Settings(_env_file=None).evidence_budget_by_mode is False
    assert evidence_budget_chars() == 7680
    assert evidence_budget_chars(grounded=False) == 7680
    assert evidence_budget_chars(grounded=True) == 7680

    monkeypatch.setenv("EVIDENCE_BUDGET_BY_MODE", "true")
    assert Settings(_env_file=None).evidence_budget_by_mode is True

    monkeypatch.setattr(s, "evidence_budget_by_mode", True)
    free_text_budget = evidence_budget_chars(grounded=False)
    claims_budget = evidence_budget_chars(grounded=True)
    assert free_text_budget == 13824
    assert claims_budget == 7680
    assert free_text_budget > claims_budget
    assert evidence_budget_chars() == 13824  # quote_claims defaults to False

    monkeypatch.setattr(s, "quote_claims", True)
    assert evidence_budget_chars() == 7680
    assert evidence_budget_chars(grounded=False) == 13824


async def test_synthesizer_and_verifier_share_mode_evidence(monkeypatch):
    from aiact.config import get_settings
    from aiact.graph import main_graph
    from aiact.graph.state import Verdict

    s = get_settings()
    monkeypatch.setattr(s, "evidence_budget_by_mode", True)
    monkeypatch.setattr(s, "quote_claims", True)  # state["grounded"]=False overrides this

    results = [{'id': i, 'round': 0, 'kind': 'search', 'output': {
        'passages': [{**_passage(i * 5 + j, 'word ' * 300)} for j in range(5)]}} for i in range(2)]
    claims_text, _ = build_evidence(results, grounded=True)
    free_text, _ = build_evidence(results, grounded=False)
    assert len(free_text) > len(claims_text)

    seen_prompts = []

    class FakeLLM:
        async def text(self, system, user, **kwargs):
            seen_prompts.append(user)
            return "Answer [Article 9]."

        async def structured(self, system, user, schema, **kwargs):
            seen_prompts.append(user)
            return Verdict(grounded=True)

    monkeypatch.setattr(main_graph, "get_llm", lambda: FakeLLM())
    state = {"question": "What applies?", "today": "2026-08-02", "results": results, "grounded": False}
    synth = await main_graph.synthesizer(state)
    await main_graph.verifier({**state, **synth})

    assert f"EVIDENCE:\n{free_text}" in seen_prompts[0]
    assert f"EVIDENCE:\n{free_text}\n\nANSWER:" in seen_prompts[1]


def test_amendment_has_parent_priority_across_searches_and_rounds(monkeypatch):
    from aiact import evidence

    base = dict(_passage(1), source="ai_act", ref="Article 31")
    change = dict(_passage(2), source="omnibus", doc_type="amendment",
                  amends=["Article 31"], linked=True)
    results = [
        {"id": 0, "kind": "search", "output": {"passages": [change]}},
        {"id": 1, "round": 1, "kind": "search", "output": {"passages": [base, _passage(3)]}},
    ]
    cost = len(evidence.build_evidence([results[0]])[0]) + 2
    for slots, expected in [(2, {"chunk:1", "chunk:2"}), (1, {"chunk:2"}), (0, set())]:
        monkeypatch.setattr(evidence, "evidence_budget_chars", lambda n=slots: n * cost)
        assert evidence.shown_passage_ids(results) == expected
        assert evidence.shown_passage_ids(results[::-1]) == expected
    monkeypatch.setattr(evidence, "evidence_budget_chars", lambda: cost)
    # Legacy replay checks the original evidence, including stale provisions.
    assert set(build_evidence(results, pair_amendments=False)[1]) == {"Article 1"}


def test_amendments_are_charged_once_and_partial_links_cannot_expose_base(monkeypatch):
    from aiact import evidence

    bases = [dict(_passage(i), source="ai_act", ref="Annex VIII") for i in (0, 1)]
    changes = [dict(_passage(i), source="omnibus", doc_type="amendment",
                    amends=["Annex VIII"], linked=True) for i in (2, 3)]
    result = {"id": 0, "kind": "search", "output": {"passages": bases + changes}}
    text, labels = build_evidence([result, dict(result, id=1)])
    assert len(labels) == 4 and text.count("evidence") == 4
    monkeypatch.setattr(evidence, "MAX_LINKED_PER_SEARCH", 1)
    assert evidence.shown_passage_ids([result]) == {"chunk:2"}


def test_standalone_lead_in_does_not_block_linked_amendment_continuation(monkeypatch):
    from aiact import evidence
    from aiact.config import get_settings
    from aiact.ingest.parse import load_corpus

    chunks = {c.id: c.to_payload() for c in load_corpus(get_settings().raw_dir)}
    for article, point, part in [(57, 22, 1), (75, 31, 0), (75, 31, 3)]:
        base = chunks[f"ai_act:article-{article}:0"]
        pair = [chunks[f"omnibus:amendment-{point}:{i}"] for i in (part, part + 1)]
        assert pair[0]["text"].rstrip().endswith(":")
        linked = [base, *(dict(p, linked=True) for p in pair)]
        for linked_id in (0, 1):
            full = {"id": linked_id, "kind": "search", "output": {"passages": linked}}
            alone = {"id": 1 - linked_id, "kind": "search", "output": {"passages": [pair[0]]}}
            expected = build_evidence([full])
            size = len(expected[0]) + 2
            lead_size = len(build_evidence([alone])[0]) + 2
            with monkeypatch.context() as patch:
                # Just enough space for each block exactly once, in source order.
                patch.setattr(evidence, "evidence_budget_chars", lambda budget=size: budget)
                assert build_evidence([full, alone]) == build_evidence([alone, full]) == expected
                patch.setattr(evidence, "evidence_budget_chars", lambda budget=size: budget - 1)
                assert evidence.shown_passage_ids([full, alone]) == {p["id"] for p in pair}
                patch.setattr(evidence, "evidence_budget_chars", lambda budget=lead_size: budget)
                assert not evidence.shown_passage_ids([full, alone])
