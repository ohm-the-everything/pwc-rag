from aiact.evidence import build_evidence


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
