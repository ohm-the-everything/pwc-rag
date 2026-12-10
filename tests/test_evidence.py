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
