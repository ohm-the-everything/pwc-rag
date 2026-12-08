"""Grounding checks: invented figures, fine-tier misattribution, the fine-tier overview.
Cases come from real eval answers (q01 Run 11, q16 agent-v3, agent-final)."""

from aiact.graph import main_graph
from aiact.graph.state import Subtask, Verdict
from aiact.grounding import (
    dates_in,
    drop_ungrounded,
    find_ungrounded,
    money_in,
    percents_in,
    tier_misattributions,
    ungrounded_figures,
)
from aiact.tools.fines import fine_tiers

EVIDENCE = ("[AI Act Article 99] ... administrative fines of up to EUR 35 000 000 or, if the "
            "offender is an undertaking, up to 7 % of its total worldwide annual turnover ... "
            "applies from 2 August 2026.")


def test_figure_formats():
    assert money_in("EUR 35 000 000, €15m, €2.8 million, 1.5 billion euro, €2bn") == {
        35e6, 15e6, 2.8e6, 1.5e9, 2e9}
    assert money_in("Article 99 of 2024, 26 deployers") == set()  # bare numbers are not money
    assert money_in("EUR 1,500,000.50 and EUR 1.500.000") == {1_500_000.5, 1_500_000}
    assert percents_in("7 %, 3% and 1 per cent") == {7, 3, 1}
    assert dates_in("2 August 2026, August 2, 2027 and 2028-08-02") == {
        "2026-08-02", "2027-08-02", "2028-08-02"}


def test_invented_threshold_is_flagged():
    # q01, Run 11: the writer invented an SME threshold
    answer = ("If you are a large undertaking (turnover >€150M), the maximum fine is "
              "**€60,000,000** [fine_calculator].")
    tool = {"max_fine_eur": 60_000_000, "explanation": "maximum EUR 60,000,000."}
    assert ungrounded_figures(answer, [EVIDENCE, "at €2bn turnover"], [tool]) == ["EUR 150,000,000"]


def test_grounded_figures_pass():
    answer = ("Up to EUR 35 million or 7% of turnover [AI Act Article 99]; at €2bn turnover "
              "that is €140m [fine_calculator]. It applies from 2 August 2026; today is 8 Dec.")
    tool = {"max_fine_eur": 140_000_000, "explanation": "maximum EUR 140,000,000."}
    assert ungrounded_figures(answer, [EVIDENCE, "We have €2bn turnover."], [tool]) == []
    # rounding to the nearest 0.5% is the same figure
    assert ungrounded_figures("about €2.33m", ["EUR 2,333,333"]) == []
    # a date or a percentage nobody stated is flagged
    assert ungrounded_figures("from 1 January 2027, up to 5%", [EVIDENCE]) == ["2027-01-01", "5%"]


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


async def test_verifier_repairs_then_removes_an_invented_figure(monkeypatch):
    class Judge:
        async def structured(self, *a, **k):
            return Verdict(grounded=True)

    monkeypatch.setattr(main_graph, "get_llm", lambda: Judge())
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


async def test_verifier_handles_the_tier_overview(monkeypatch):
    # Run 12 crashed here: the overview has no computed max_fine_eur
    class Judge:
        async def structured(self, *a, **k):
            return Verdict(grounded=True)

    monkeypatch.setattr(main_graph, "get_llm", lambda: Judge())
    tiers = fine_tiers()
    state = {"question": "What is our maximum fine under the AI Act?", "today": "2026-12-08",
             "citations": ["fine_calculator"], "round": 0,
             "answer": ("It depends on the breach: up to EUR 35,000,000 or 7% for prohibited "
                        "practices, EUR 15,000,000 or 3% for operator obligations "
                        "[fine_calculator]. Please give your turnover and company size."),
             "results": [{"id": 0, "kind": "fine", "query": "tiers", "output": tiers}]}
    out = await main_graph.verifier(state)
    assert out["verdict"]["action"] == "accept", out["verdict"]
