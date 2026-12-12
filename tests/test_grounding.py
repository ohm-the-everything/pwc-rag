"""Grounding checks: invented figures, fine-tier misattribution, the fine-tier overview.
Cases come from real eval answers (q01 Run 11, q16 agent-v3, agent-final)."""

from types import SimpleNamespace

import pytest

from aiact import runtime_config
from aiact.config import Settings
from aiact.graph import main_graph
from aiact.graph.state import Claim, Draft, Subtask, Verdict
from aiact.grounding import (
    cap_pairs,
    claim_context_problems,
    dates_in,
    drop_ungrounded,
    dropped_conditions,
    exception_context,
    find_ungrounded,
    mentions_amount,
    mentions_date,
    money_in,
    numeric_amounts,
    percents_in,
    quote_found,
    render_claims,
    resolve_source,
    tier_misattributions,
    ungrounded_figures,
)
from aiact.llm import OllamaLLM
from aiact.tools.fines import fine_tiers

EVIDENCE = ("[AI Act Article 99] ... administrative fines of up to EUR 35 000 000 or, if the "
            "offender is an undertaking, up to 7 % of its total worldwide annual turnover ... "
            "applies from 2 August 2026.")


def test_figure_formats():
    assert money_in("EUR 35 000 000, €15m, €2.8 million, 1.5 billion euro, €2bn") == {
        35e6, 15e6, 2.8e6, 1.5e9, 2e9}
    assert money_in("Article 99 of 2024, 26 deployers") == set()  # bare numbers are not money
    assert money_in("EUR 1,500,000.50 and EUR 1.500.000") == {1_500_000.5, 1_500_000}
    assert ungrounded_figures("From 2 Dec 2027 or 2.12.2028", []) == ["2027-12-02", "2028-12-02"]
    assert percents_in("7 %, 3% and 1 per cent") == {7, 3, 1}
    assert dates_in("2 August 2026, August 2, 2027 and 2028-08-02") == {
        "2026-08-02", "2027-08-02", "2028-08-02"}


def test_grounded_figures_pass():
    answer = ("Up to EUR 35 million or 7% of turnover [AI Act Article 99]; at €2bn turnover "
              "that is €140m [fine_calculator]. It applies from 2 August 2026; today is 8 Dec.")
    tool = {"max_fine_eur": 140_000_000, "explanation": "maximum EUR 140,000,000."}
    assert ungrounded_figures(answer, [EVIDENCE, "We have €2bn turnover."], [tool]) == []
    # rounding to the nearest 0.5% is the same figure
    assert ungrounded_figures("about €2.33m", ["EUR 2,333,333"]) == []
    # a date or a percentage nobody stated is flagged
    assert ungrounded_figures("from 1 January 2027, up to 5%", [EVIDENCE]) == ["2027-01-01", "5%"]


@pytest.mark.parametrize("mark", ["**", "*", "_", "__", "`"])
def test_formatted_figures_match_in_answers_and_sources(mark):
    answer = (f"EUR {mark}900,000{mark} and €{mark}500,000{mark} from "
              f"{mark}3 April{mark}\n2028 at {mark}50{mark}%.")
    plain = "EUR 900,000 and €500,000 from 3 April 2028 at 50%."
    assert find_ungrounded(answer, ["no figures"]) == {
        ("money", 900_000), ("money", 500_000), ("pct", 50), ("date", "2028-04-03")}
    assert not find_ungrounded(answer, [plain])
    assert not find_ungrounded(plain, [answer])
    assert mentions_amount(answer, 900_000) and not mentions_amount(answer, 50)
    assert mentions_amount(f"EUR {mark}15{mark} million", 15_000_000)
    assert mentions_date(answer, "2028-04-03")
    assert cap_pairs(f"{mark}7%{mark} of turnover or EUR {mark}15 million{mark}") == {(15e6, 7)}


def test_numeric_amounts_keep_offsets_into_the_original_question():
    question = "**SME** with\n  EUR 18.5 million turnover"
    (token, value), = numeric_amounts(question)
    assert question[token.start():token.end()] == "EUR 18.5 million"
    assert value == 18_500_000


@pytest.mark.parametrize("mark", ["**", "*", "_", "__", "`"])
async def test_verifier_and_scoring_check_formatted_tool_figures_and_caps(mark):
    from aiact.scoring import score_row

    q = {"question": "What fine and deadline apply?", "in_scope": True, "expected_refs": [],
         "facts": [["eur:15000000"], ["date:2028-04-03"]], "tools": []}
    results = [{"id": 0, "kind": "fine", "output": {
        "max_fine_eur": 15_000_000, "explanation": "EUR 15 million or 3%. EUR 35 million or 7%."}},
        {"id": 1, "kind": "deadline", "output": {"applies_from": "2028-04-03"}}]
    answer = (f"EUR {mark}15{mark} million or {mark}3%{mark} [fine_calculator]. "
              f"From {mark}3 April{mark}\n2028 [deadline_calculator].")
    state = {"question": q["question"], "results": results, "answer": answer,
             "citations": main_graph.extract_citations(answer)}
    assert (await main_graph.verifier(state))["verdict"]["action"] == "accept"
    row = score_row(q, answer, state["citations"], [], None, True, results)
    assert row["fully_correct"] and not row["ungrounded_figures"]

    wrong = (f"EUR {mark}15 million{mark} or {mark}7%{mark} [fine_calculator]. "
             f"EUR {mark}35,000,000{mark} or {mark}7%{mark} [AI Act Article 26]. "
             f"EUR {mark}900,000{mark} from {mark}3 April{mark} 2029 at {mark}50{mark}%.")
    cited = main_graph.extract_citations(wrong)
    verdict = (await main_graph.verifier({**state, "answer": wrong, "citations": cited}))["verdict"]
    row = score_row(q, wrong, cited, [], None, True, results)
    assert verdict["action"] == "repair"
    assert verdict["ungrounded_figures"] == row["ungrounded_figures"] == [
        "2029-04-03", "EUR 900,000", "50%"]
    assert "fine cap 'EUR 15,000,000 or 7%' does not match the evidence" in verdict["code_problems"]
    assert row["contradictions"] == ["cap EUR 15,000,000 or 7% (statute: 3%)"]
    (tier,) = row["tier_misattributions"]
    assert "Article 26" in tier and tier in verdict["code_problems"]


def test_drop_removes_only_the_invented_sentence():
    answer = ("- **Fine:** For SMEs the threshold is €150m. The maximum is €60,000,000 "
              "[fine_calculator].\n- **Date:** 2 August 2026.\n- Large firms above €500m pay more.")
    bad = find_ungrounded(answer, [EVIDENCE], [{"max_fine_eur": 60e6}])
    new, removed = drop_ungrounded(answer, bad)
    assert removed == ["EUR 150,000,000", "EUR 500,000,000"]
    assert "€150m" not in new and "€60,000,000" in new and "2 August 2026" in new
    assert "500m" not in new and len(new.splitlines()) == 2  # the emptied bullet is gone
    # a sentence that also carries a tool figure is kept (the tool figure must stay)
    new2, removed2 = drop_ungrounded("Above €150m the fine is €60,000,000.", bad, {("money", 60e6)})
    assert removed2 == [] and "€150m" in new2


def test_drop_removes_soft_wrapped_figures_and_preserves_list_items():
    sentence = "The fine is up to EUR\n900,000 for you."
    answer = f"{sentence} Other text.\n\n- {sentence}\n- {sentence} Keep this.\n- Next item."
    bad = find_ungrounded(answer, [])
    assert drop_ungrounded(answer, bad) == (
        "Other text.\n\n- Keep this.\n- Next item.", ["EUR 900,000"])


def test_tier_misattribution():
    # agent-v3, q16: the Art. 99(3) cap applied to operator and GPAI duties
    assert tier_misattributions(
        "For obligations under Articles 16, 22-26, the maximum fine is EUR 35,000,000 or 7% "
        "of total worldwide annual turnover.")
    assert tier_misattributions("The Commission may impose fines up to EUR 35,000,000 or 7% "
                                "[AI Act Article 101].")
    # right tier, contrast, several pairs, no article: no flag
    assert not tier_misattributions("Breaching Article 26 costs up to EUR 15,000,000 or 3% "
                                    "[AI Act Article 99(4)].")
    assert not tier_misattributions("For infringements excluding those under Article 5, the "
                                    "maximum is EUR 15,000,000 or 3%.")
    assert not tier_misattributions("Article 5 breaches: EUR 35m or 7%; Article 26: EUR 15m or 3%.")
    assert not tier_misattributions("The maximum fine is EUR 35m or 7% of turnover.")


def test_cap_pairs_do_not_cross_list_items_or_paragraphs():
    assert not cap_pairs("- Prohibited practices: EUR 35,000,000\n- Operator obligations: 3% of turnover")
    assert not cap_pairs("EUR 35,000,000\n\n3% of turnover")
    assert cap_pairs("- EUR 35,000,000 or\n  7% of turnover") == {(35_000_000, 7)}


def test_wrapped_cap_and_citation_stay_in_their_own_list_item():
    answer = ("* EUR **35,000,000** or\n  _7%_\n  [AI Act Article 26]\n"
              "* EUR `15 million` or 3% [AI Act Article 26]")
    assert tier_misattributions(answer) == tier_misattributions("EUR 35m or 7% [AI Act Article 26]")


def test_fine_question_without_facts_gets_all_tiers():
    q = "What is our maximum fine under the AI Act?"
    plan = main_graph.validate_plan([Subtask(kind="search", query="AI Act fines")], q, 4)
    assert plan[0].kind == "fine" and plan[0].violation_type is None
    out = fine_tiers()
    assert {t["fixed_cap_eur"] for t in out["tiers"]} == {35e6, 15e6, 7.5e6}
    assert "EUR 35,000,000 or 7%" in out["explanation"]
    # every tier figure the overview states is grounded by the overview itself
    assert ungrounded_figures(out["explanation"], [], [out]) == []
    # not for questions that only mention fines
    assert not main_graph._FINE_AMOUNT_Q.search("Do fines apply to public authorities?")


async def test_verifier_repairs_then_removes_an_invented_figure():
    tool = {"max_fine_eur": 60_000_000, "explanation": "maximum EUR 60,000,000."}
    state = {"question": "Maximum fine at €2bn turnover for provider obligations?",
             "today": "2026-12-08", "citations": ["fine_calculator"], "round": 0,
             "answer": "The maximum is €60,000,000 [fine_calculator]. SMEs are firms under €150m.",
             "results": [{"id": 0, "kind": "fine", "query": "f", "output": tool}]}
    out = await main_graph.verifier(state)
    assert out["verdict"]["action"] == "repair"
    assert "EUR 150,000,000" in out["verdict"]["ungrounded_figures"]
    out = await main_graph.verifier({**state, "round": 1})  # the repair did not fix it
    assert out["verdict"]["action"] == "give_up"
    assert "€150m" not in out["answer"] and "€60,000,000" in out["answer"]
    assert "Removed a statement" in out["answer"] and "⚠️" not in out["answer"]


async def test_verifier_handles_the_tier_overview():
    # Run 12 crashed here: the overview has no computed max_fine_eur
    tiers = fine_tiers()
    state = {"question": "What is our maximum fine under the AI Act?", "today": "2026-12-08",
             "citations": ["fine_calculator"], "round": 0,
             "answer": ("It depends on the breach: up to EUR 35,000,000 or 7% for prohibited "
                        "practices, EUR 15,000,000 or 3% for operator obligations "
                        "[fine_calculator]. Please give your turnover and company size."),
             "results": [{"id": 0, "kind": "fine", "query": "tiers", "output": tiers}]}
    out = await main_graph.verifier(state)
    assert out["verdict"]["action"] == "accept", out["verdict"]


# ----------------------------------------------------------------- quote-backed claims


@pytest.fixture
def claims_on(monkeypatch):
    """Grounded facts is opt-in (QUOTE_CLAIMS=false by default); these tests switch it on."""
    monkeypatch.setattr(main_graph, "_full_text", lambda label: None)
    runtime_config.apply(settings={"quote_claims": True})
    yield
    runtime_config.reset()


ART_99_6 = ("6.   In the case of SMEs, including start-ups, each fine referred to in this "
            "Article shall be up to the percentages or amount referred to in paragraphs 3, 4 "
            "and 5, whichever thereof is lower.")


def test_quote_must_be_verbatim():
    assert quote_found("up to the percentage", ART_99_6)
    assert quote_found("In the case of SMEs, including start-ups, each fine", ART_99_6)
    assert quote_found("in the case of SME ... whichever thereof is lower", ART_99_6)  # plural, elision
    assert quote_found("referred to in paragraphs 3, 4 and 5", ART_99_6)
    # q16, Run 13: an invented rule is not in the text
    assert not quote_found("SMEs do not receive a reduction for prohibited practices", ART_99_6)
    assert not quote_found("whichever thereof is higher", ART_99_6)  # one word reverses the rule
    assert not quote_found("whichever thereof is lower ... in the case of SMEs", ART_99_6)
    assert not quote_found("SMEs", ART_99_6)  # too short to prove anything
    assert not quote_found("each fine ... x", ART_99_6)  # every elided part needs 2+ words


def test_source_resolution_and_rendering():
    labels = {"AI Act Article 99": "4. Operators...", "fine_calculator": "",
              "Omnibus Art. 1(38) → Article 99": "‘6a. Small mid-caps..."}
    assert resolve_source("AI Act Article 99(9)", labels) is None
    assert resolve_source("AI Act Article 99 unrelated words", labels) is None
    assert resolve_source("AI Act Article 99(4)", labels) == "AI Act Article 99"
    assert resolve_source("AI Act Article 99, para. 4", labels) == "AI Act Article 99"
    assert resolve_source("[fine_calculator]", labels) == "fine_calculator"
    assert resolve_source("AI Act Article 9", labels) is None  # not a prefix match on digits
    assert resolve_source("Omnibus Art. 1(38) → Article 99(6a)", labels) == "Omnibus Art. 1(38) → Article 99"
    out = render_claims([{"text": "Yes [AI Act Article 6].", "source": "AI Act Article 6"},
                         {"text": "From 2 December 2027.", "source": "deadline_calculator"}],
                        "the fine amount")
    assert out.startswith("Yes. [AI Act Article 6]") or out.startswith("Yes [AI Act Article 6]")
    assert "- From 2 December 2027. [deadline_calculator]" in out
    assert out.endswith("Not covered by the sources: the fine amount")


class _Writer:
    """Fake LLM: returns `drafts` in turn for the writer, a clean verdict for the checker."""

    def __init__(self, drafts):
        self.drafts = list(drafts)

    async def structured(self, system, user, schema, **k):
        if schema is Draft:
            return self.drafts.pop(0)
        return Verdict(grounded=True)

    async def text(self, *a, **k):
        return "free-text answer [AI Act Article 99]"


def _state():
    passage = {"id": "a99-6", "citation": "AI Act Article 99", "title": "Penalties",
               "doc_type": "regulation", "text": ART_99_6}
    return {"question": "Do SMEs get lower fines for prohibited practices?", "today": "2026-12-08",
            "round": 0, "results": [{"id": 0, "kind": "search", "query": "q",
                                     "output": {"passages": [passage]}}]}


GOOD = Claim(source="AI Act Article 99", quote="each fine referred to in this Article shall be up "
             "to the percentages or amount referred to in paragraphs 3, 4 and 5",
             text="Yes: for SMEs the lower amount applies in every tier, including prohibited practices.")
BAD = Claim(source="AI Act Article 99", quote="SMEs do not receive a reduction for prohibited practices",
            text="SMEs do not receive a reduction for prohibited practices.")


async def test_claims_failed_quote_is_repaired_then_removed(monkeypatch, claims_on):
    llm = _Writer([Draft(claims=[GOOD, BAD]), Draft(claims=[GOOD, BAD])])
    monkeypatch.setattr(main_graph, "get_llm", lambda: llm)
    st = _state()
    st.update(await main_graph.synthesizer(st))
    assert [c["quote_found"] for c in st["claims"]] == [True, False]
    v = await main_graph.verifier(st)
    assert v["verdict"]["action"] == "repair"
    assert "claim 2: its quote is not in [AI Act Article 99] word for word" in v["verdict"]["unsupported_claims"]
    st.update(v)
    st.update(await main_graph.synthesizer(st))  # the repair repeats the bad claim
    v = await main_graph.verifier(st)
    assert v["verdict"]["action"] == "give_up"
    assert "do not receive" not in v["answer"] and "every tier" in v["answer"]
    assert "Removed 1 statement" in v["answer"] and "⚠️" not in v["answer"]
    assert v["citations"] == ["AI Act Article 99"]


async def test_empty_claims_fall_back_to_text(monkeypatch, claims_on):
    monkeypatch.setattr(main_graph, "get_llm", lambda: _Writer([Draft(claims=[])]))
    out = await main_graph.synthesizer(_state())
    detail = out["trace"][-1]["detail"]
    assert detail["claims_fallback"] and detail["mode"] == "text"
    assert "claims_fallback_reason" not in detail
    assert out["answer"].startswith("free-text") and out["claims"] == []


async def test_claims_writer_cap_and_truncation_trace(monkeypatch, caplog):
    class FakeChat:
        def __init__(self, *, num_predict, format=None, **kwargs):
            self.cap = num_predict
            self.schema = format["title"] if format else None

        async def ainvoke(self, messages):
            if self.schema == "Draft":
                assert self.cap == 2300
                return SimpleNamespace(content='{"claims":[', response_metadata={"done_reason": "length"})
            if self.schema == "Verdict":
                assert self.cap == 1024
                return SimpleNamespace(content='{"grounded":true}')
            return SimpleNamespace(content="free-text answer [AI Act Article 99]")

    monkeypatch.setattr("langchain_ollama.ChatOllama", FakeChat)
    monkeypatch.setenv("MAX_TOKENS_CLAIMS", "2300")
    llm = OllamaLLM(Settings(_env_file=None))
    monkeypatch.setattr(main_graph, "get_llm", lambda: llm)

    out = await main_graph.synthesizer({**_state(), "grounded": True})
    detail = out["trace"][-1]["detail"]
    assert detail["claims_fallback"] and detail["mode"] == "text"
    assert detail["claims_fallback_reason"] == "truncated"
    assert "Claims writer output was truncated" in caplog.text
    assert out["answer"].startswith("free-text")
    assert (await llm.structured("system", "question", Verdict)).grounded


async def test_gap_claims_and_misfiled_flags(monkeypatch, claims_on):
    # Run 14: 'not covered' statements filed as claims with source 'not_covered'
    gap = Claim(source="not_covered", quote="-", text="The breach type is needed for a figure.")
    llm = _Writer([Draft(claims=[GOOD, gap])])
    monkeypatch.setattr(main_graph, "get_llm", lambda: llm)
    st = _state()
    st.update(await main_graph.synthesizer(st))
    assert len(st["claims"]) == 1 and "not_covered" not in st["answer"]
    assert st["answer"].endswith("Not covered by the sources: The breach type is needed for a figure.")

    # Run 14: the checker wrote its numbered flag into missing_evidence -> repair, not replan
    class Misfiles(_Writer):
        async def structured(self, system, user, schema, **k):
            return Verdict(grounded=False, missing_evidence="1: SMEs pay the lower amount.")

    monkeypatch.setattr(main_graph, "get_llm", lambda: Misfiles([]))
    v = await main_graph.verifier(st)
    assert v["verdict"]["action"] == "repair" and v["verdict"]["missing_evidence"] == ""
    assert "1: SMEs pay the lower amount." in v["verdict"]["unsupported_claims"]


async def test_grounded_per_question_overrides_setting(monkeypatch, claims_on):
    """A question's `grounded` flag wins over the quote_claims setting, both ways."""
    monkeypatch.setattr(main_graph, "get_llm", lambda: _Writer([Draft(claims=[GOOD])]))
    state = _state()
    assert not (await main_graph.synthesizer({**state, "grounded": False}))["claims"]
    runtime_config.apply(settings={"quote_claims": False})
    assert (await main_graph.synthesizer({**state, "grounded": True}))["claims"]


# ------------------------------------------- conditions a claim must keep (q02, q13 on the pod)

ART_27_1 = ("1.   Prior to deploying a high-risk AI system referred to in Article 6(2), with the "
            "exception of high-risk AI systems intended to be used in the area listed in point 2 "
            "of Annex III, deployers that are bodies governed by public law, or are private "
            "entities providing public services, and deployers of high-risk AI systems referred "
            "to in points 5 (b) and (c) of Annex III, shall perform an assessment of the impact "
            "on fundamental rights that the use of such system may produce.")
ART_5_1_H = ("(g) the use of biometric categorisation systems;\n(h) the use of 'real-time' remote "
             "biometric identification systems in publicly accessible spaces for the purposes of "
             "law enforcement, unless and in so far as such use is strictly necessary for one of "
             "the following objectives:\n(i) the targeted search for specific victims of "
             "abduction;\n(ii) the prevention of a specific threat to life;\n(iii) the "
             "localisation or identification of a person suspected of having committed a "
             "criminal offence, for the purpose of conducting a criminal investigation.")


def test_claim_that_drops_who_a_rule_applies_to_is_flagged():
    quote = ART_27_1[5:ART_27_1.index(" shall perform")]
    broad = ("Deployers must carry out a fundamental rights impact assessment before deploying, "
             "except for systems in the area listed in point 2 of Annex III.")
    exact = ("Deployers that are public bodies or private entities providing public services, "
             "and deployers of Annex III 5(b)/(c) systems, must do the assessment; critical "
             "infrastructure (Annex III point 2) is excepted.")
    assert any("public law" in condition for condition in dropped_conditions(quote, broad))
    assert dropped_conditions(quote, exact) == []


def test_quote_from_an_exception_list_must_be_called_an_exception():
    quote = "(iii) the localisation or identification of a person suspected of having committed"
    lead = exception_context(quote, ART_5_1_H)
    assert lead and "unless and in so far as" in lead
    as_rule = claim_context_problems(quote, "Prohibited: AI that locates criminal suspects.", ART_5_1_H)
    as_exception = claim_context_problems(
        quote, "Real-time identification is allowed, as an exception, to locate suspects.", ART_5_1_H)
    assert as_rule["exception_lead"] and not as_exception["exception_lead"]
    # an item of the main list is not an exception
    assert exception_context("(g) the use of biometric categorisation systems", ART_5_1_H) is None


@pytest.mark.parametrize(("claim", "flagged"), [
    ("Localising suspects is prohibited unless authorized under law-enforcement conditions.", True),
    ("Localising suspects is not allowed unless authorized.", True),
    ("Localising suspects is an exception to the general prohibition.", False),
    ("Localising suspects is not prohibited when the conditions are met.", False),
])
def test_exception_claim_polarity(claim, flagged):
    quote = "(iii) the localisation or identification of a person suspected of having committed"
    assert bool(claim_context_problems(quote, claim, ART_5_1_H)["exception_lead"]) is flagged


def test_condition_checks_do_not_flag_word_forms_or_carve_outs():
    # 'verified' / 'verify': word forms of the same condition (q12 false alarm)
    q = "unless that identification has been separately verified and confirmed by at least two natural persons"
    assert dropped_conditions(q, "Deployers must separately verify and confirm the identification "
                                 "by two natural persons.") == []
    # 'exceptionally' is not an exception list (q05 false alarm)
    src = "providers may exceptionally process special categories of personal data to the extent that:\n(a) the bias detection"
    assert exception_context("(a) the bias detection", src) is None
    # a dated rule with a carve-out is not an exception list (q08 false alarm)
    src = "(c) Chapter III, with the exception of Article 6(5), shall apply from:\n(i) 2 December 2027 for"
    assert exception_context("(i) 2 December 2027 for", src) is None


def _state27():
    passage = {"id": "a27-1", "citation": "AI Act Article 27", "title": "FRIA",
               "doc_type": "regulation", "text": ART_27_1}
    return {"question": "Who has to carry out a fundamental rights impact assessment?",
            "today": "2026-12-08", "round": 0,
            "results": [{"id": 0, "kind": "search", "query": "q", "output": {"passages": [passage]}}]}


BROAD = Claim(source="AI Act Article 27", quote=ART_27_1[5:ART_27_1.index(" shall perform")],
              text="Every deployer must carry out a fundamental rights impact assessment.")


async def test_broad_claim_is_repaired_then_shown_with_its_quote(monkeypatch, claims_on):
    llm = _Writer([Draft(claims=[BROAD]), Draft(claims=[BROAD])])
    monkeypatch.setattr(main_graph, "get_llm", lambda: llm)
    st = _state27()
    st.update(await main_graph.synthesizer(st))
    assert st["claims"][0]["quote_found"] and st["claims"][0]["dropped_conditions"]
    v = await main_graph.verifier(st)
    assert v["verdict"]["action"] == "repair"
    assert any("drops a condition" in x for x in v["verdict"]["unsupported_claims"])
    st.update(v)
    st.update(await main_graph.synthesizer(st))  # the repair repeats the broad claim
    v = await main_graph.verifier(st)
    assert v["verdict"]["action"] == "give_up"
    # kept, not removed, with the law's own words next to it, and no warning for it
    assert "bodies governed by public law" in v["answer"] and "Removed" not in v["answer"]
    assert "⚠️" not in v["answer"]
