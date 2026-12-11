"""Deterministic evidence completion (aiact.graph.completion) with an in-memory store."""

import pytest

from aiact import evidence
from aiact.graph import completion
from aiact.retrieval.store import Passage


def _p(id_, ref, refs, text="text", source="ai_act", doc_type="article", point="", section=""):
    return Passage(id=id_, citation=f"{'AI Act' if source == 'ai_act' else 'Omnibus'} {ref}", ref=ref,
                   source=source, doc_type=doc_type, title="", text=text, amends=[],
                   point=point, references=refs, section=section)


ART5 = [_p(f"ai_act:article-5:{i}", "Article 5", ["Article 5", "Article 5(1)"], f"part {i}")
        for i in range(4)]
ART99 = [_p("ai_act:article-99:0", "Article 99", ["Article 99", "Article 99(3)"]),
         _p("ai_act:article-99:1", "Article 99", ["Article 99", "Article 99(4)"])]
ANNEX_I = [_p("ai_act:annex-i-a-11:0", "Annex I", ["Annex I", "Annex I(11)"], "medical devices",
              doc_type="annex", point="11", section="A"),
           _p("ai_act:annex-i-b-19:0", "Annex I", ["Annex I", "Annex I(19)"], "aviation",
              doc_type="annex", point="19", section="B")]
OMNIBUS40 = [_p("omnibus:amendment-40:0", "Amendment 40", ["Article 1", "Article 1(40)"],
                source="omnibus", doc_type="amendment")]
ART4 = [_p("ai_act:article-4:0", "Article 4", ["Article 4"], "ensure a sufficient level of AI literacy")]
OMNIBUS5 = _p("omnibus:amendment-5:0", "Amendment 5", ["Article 1", "Article 1(5)"],
              "take measures to support AI literacy", source="omnibus", doc_type="amendment")
OMNIBUS5.amends = ["Article 4"]
ANNEX_III = [_p(f"ai_act:annex-iii-{i}:0", "Annex III", ["Annex III", f"Annex III({i})"], f"area {i}",
                doc_type="annex", point=str(i)) for i in range(1, 9)]
ANNEX_VIII = [_p(f"ai_act:annex-viii-{sec.lower()}-{i}:0", "Annex VIII", ["Annex VIII", f"Annex VIII({i})"],
                 f"{sec}{i}", doc_type="annex", point=str(i), section=sec)
              for sec in "AC" for i in range(1, 4)]


class Store:
    chunks = ART5 + ART99 + ANNEX_I + OMNIBUS40 + ART4 + ANNEX_III + ANNEX_VIII

    def amendments_for(self, refs):
        return [Passage(**OMNIBUS5.to_dict())] if "Article 4" in refs else []

    def provision_chunks(self, source, provision, limit=24):
        key = provision
        while True:
            found = [c for c in self.chunks if c.source == source and key in c.references]
            if found or "(" not in key:
                return [Passage(**c.to_dict()) for c in found]
            key = key[:key.rindex("(")]

    def rerank(self, query, passages, k=None):  # last chunk "fits" best, unless text matches
        return sorted(passages, key=lambda p: (p.text in query, p.id), reverse=True)[: k or 5]


def _search(id_, passages, round_=0):
    return {"id": id_, "round": round_, "kind": "search", "query": "q",
            "output": {"passages": [dict(p.to_dict(), relevant=True) for p in passages]}}


def _tool(id_, kind, basis):
    return {"id": id_, "round": 0, "kind": kind, "query": kind,
            "output": {"explanation": "tool answer", "legal_basis": basis}}


def test_tool_bases_parse_both_regulations():
    results = [_tool(0, "deadline", "Art. 113(c)(i) as amended by Omnibus Art. 1(40)"),
               _tool(1, "fine", ["Art. 99(3) AI Act", "Art. 99(6a) AI Act, inserted by Omnibus Art. 1(38)"]),
               {"id": 2, "kind": "fine", "error": "boom", "query": "fine"}]
    got = [(r.source, r.provision, r.why) for r in completion.tool_bases(results)]
    assert got == [("ai_act", "Article 113(c)(i)", "deadline"), ("omnibus", "Article 1(40)", "deadline"),
                   ("ai_act", "Article 99(3)", "fine"), ("ai_act", "Article 99(6a)", "fine"),
                   ("omnibus", "Article 1(38)", "fine")]


@pytest.mark.parametrize("question, expected", [
    ("Which AI practices are prohibited under the AI Act? Name at least three.", True),
    ("Name at least three distinct elements the assessment must contain.", True),
    ("List the obligations of importers.", True),
    ("What is the maximum fine for an SME with €40m turnover?", False),
    ("Is an AI system used to evaluate creditworthiness considered high-risk?", False),
    ("Which date applies to us?", False),
    ("Which high-risk systems are listed in Annex III?", True),
    ("Please list all areas in Annex III.", True),
    ("Does the list in Annex III include credit scoring?", False),
    ("Under Article 5, list three prohibited AI practices.", True),
    ("Would you list prohibited AI practices?", True),
    ("Is my system on the list, or not?", False),
])
def test_enumeration_detection(question, expected):
    assert completion.is_enumeration(question) is expected


def test_named_and_tool_provisions_are_added_once_and_only_when_missing():
    results = [_search(0, [ART99[0]]), _tool(1, "fine", ["Art. 99(3) AI Act", "Art. 99(4) AI Act"]),
               _tool(2, "deadline", "Art. 113 as amended by Omnibus Art. 1(40)")]
    extra, detail = completion.complete(Store(), "What does Article 99(4) say?", results, 3, 0)
    (added,) = extra
    assert [p["id"] for p in added["output"]["passages"]] == ["ai_act:article-99:1", "omnibus:amendment-40:0"]
    assert added["id"] == 3 and added["rank_offset"] == 1 and added["kind"] == "search"
    assert any("Article 113 not in the corpus" in n for n in detail["required"])
    # Art. 99(3) was shown already, Art. 99(4) is named twice: fetched once
    assert sum("Article 99(4)" in n for n in detail["required"]) == 1


def test_annex_section_named_in_the_question_decides_the_chunk():
    q = "From when do the rules apply to products covered by Annex I, such as medical devices in Section A?"
    extra, _ = completion.complete(Store(), q, [_search(0, [ART99[0]])], 1, 0)
    assert [p["id"] for p in extra[0]["output"]["passages"]] == ["ai_act:annex-i-a-11:0"]


def test_enumeration_adds_the_rest_of_the_list_in_order():
    results = [_search(0, [ART5[1], ART99[0]])]
    extra, detail = completion.complete(Store(), "Which AI practices are prohibited? Name at least three.",
                                        results, 1, 0)
    assert detail["enumeration"] == {"unit": "Article 5(1)",
                                     "added": ["ai_act:article-5:0", "ai_act:article-5:2", "ai_act:article-5:3"]}
    assert [p["id"] for p in extra[0]["output"]["passages"]] == detail["enumeration"]["added"]


def test_no_enumeration_without_a_list_question():
    extra, detail = completion.complete(Store(), "What does the AI Act prohibit in Article 5?",
                                        [_search(0, [ART5[1]])], 1, 0)
    assert "enumeration" not in detail
    assert not [r for r in extra if r["query"].startswith("complete list")]


def test_completion_ranks_with_each_searchs_second_passage(monkeypatch):
    """Offset 1: a completion passage ties with each search's second passage (the search
    wins the tie, lower result id) and comes before every third or later passage."""
    a = _search(0, [ART99[0], ART99[1], ART5[3]])
    extra = dict(_search(1, [ART5[0]]), rank_offset=1)
    one_block = len(evidence.select_evidence([extra])[0][2][0][3]) + 2
    for blocks, expected in [(1, {"ai_act:article-99:0"}),
                             (2, {"ai_act:article-99:0", "ai_act:article-99:1"}),
                             (3, {"ai_act:article-99:0", "ai_act:article-99:1", "ai_act:article-5:0"})]:
        monkeypatch.setattr(evidence, "evidence_budget_chars", lambda b=blocks: b * one_block + 1)
        assert evidence.shown_passage_ids([a, extra]) == expected


def test_completed_provision_brings_its_amendment():
    extra, detail = completion.complete(Store(), "What does Article 4 require?", [_search(0, [ART99[0]])], 1, 0)
    passages = extra[0]["output"]["passages"]
    assert [(p["id"], bool(p.get("linked"))) for p in passages] == [
        ("ai_act:article-4:0", False), ("omnibus:amendment-5:0", True)]
    assert detail["linked"] == ["Omnibus Amendment 5"]


def test_fine_tier_overview_bases_are_required():
    tiers = {"id": 1, "round": 0, "kind": "fine", "query": "fine",
             "output": {"explanation": "tiers", "tiers": [{"legal_basis": "Art. 99(3) AI Act"},
                                                         {"legal_basis": "Art. 101(1) AI Act"}]}}
    assert [r.provision for r in completion.tool_bases([tiers])] == ["Article 99(3)", "Article 101(1)"]


def test_annex_section_is_case_insensitive():
    assert completion.annex_section("annex viii point 2 section c", "Annex VIII") == "C"


def test_list_stays_in_its_annex_section_and_gets_its_own_cap():
    results = [_search(0, [ANNEX_VIII[3]])]  # Section C point 1
    extra, detail = completion.complete(Store(), "List the information required by Annex VIII Section C.",
                                        results, 1, 0)
    assert detail["enumeration"]["unit"] == "Annex VIII Section C"
    assert detail["enumeration"]["added"] == ["ai_act:annex-viii-c-2:0", "ai_act:annex-viii-c-3:0"]
    big = completion.complete(Store(), "Which areas are listed in Annex III?", [_search(0, [ANNEX_III[0]])], 1, 0)[0]
    listed = big[0]
    assert len(listed["output"]["passages"]) == 6 and listed["passage_cap"] == 6
    assert len(evidence.shown_passage_ids([_search(0, [ANNEX_III[0]]), listed])) == 7


def test_fetched_provision_seeds_an_enumeration_when_searches_found_nothing():
    extra, detail = completion.complete(Store(), "List all areas in Annex III.", [_search(0, [])], 1, 0)
    assert detail["enumeration"]["unit"] == "Annex III"
    assert len(detail["enumeration"]["added"]) == 6


def test_enumeration_seed_follows_the_latest_round():
    results = [_search(0, [ART5[1]], round_=0), _search(1, [ANNEX_III[2]], round_=1)]
    _, detail = completion.complete(Store(), "Which areas are listed?", results, 2, 1)
    assert detail["enumeration"]["unit"] == "Annex III"


def test_reranker_off_picks_document_order(monkeypatch):
    from aiact.config import get_settings
    monkeypatch.setattr(get_settings(), "use_reranker", False)

    class NoRerank(Store):
        def rerank(self, *a, **k):
            raise AssertionError("reranker is off")

    extra, _ = completion.complete(NoRerank(), "What does Article 5(1) prohibit?", [_search(0, [])], 1, 0)
    assert extra[0]["output"]["passages"][0]["id"] == "ai_act:article-5:0"


def test_search_passages_seed_the_list_before_fetched_provisions():
    q = "List the prohibited AI practices and explain how Article 99(4) affects fines."
    _, detail = completion.complete(Store(), q, [_search(0, [ART5[1]])], 1, 0)
    assert detail["enumeration"]["unit"] == "Article 5(1)"


def test_amendment_links_are_not_cut_before_the_evidence_caps():
    store = Store()
    many = [Passage(**dict(OMNIBUS5.to_dict(), id=f"omnibus:amendment-5:{i}")) for i in range(6)]
    store.amendments_for = lambda refs: many
    links = completion.linked_amendments(store, [ART4[0]], set())
    assert len(links) == 6


def test_list_unit_reads_paragraphs_in_numeric_order_and_past_single_chunk_ones():
    # one chunk holds paragraphs 1, 3 and 10 (stored sorted as text); only 3 spans chunks
    art = [_p("ai_act:article-108:0", "Article 108",
              ["Article 108", "Article 108(1)", "Article 108(10)", "Article 108(3)"]),
           _p("ai_act:article-108:1", "Article 108", ["Article 108", "Article 108(3)"])]

    class S(Store):
        chunks = art

    seed = [dict(art[0].to_dict())]
    unit, chunks = completion.list_unit(S(), seed)
    assert unit == "Article 108(3)" and [c.id for c in chunks] == [a.id for a in art]
    assert completion._paragraph_order("Article 2(5)") < completion._paragraph_order("Article 2(10)")
