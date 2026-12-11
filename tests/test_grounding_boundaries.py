import pytest

from aiact.grounding import (
    cap_pairs,
    dates_in,
    dropped_conditions,
    exception_context,
    money_in,
    quote_found,
    render_claims,
    tier_misattributions,
    ungrounded_figures,
)


def test_normalized_dates_keep_only_real_calendar_days():
    assert dates_in("29 Feb 2024, 29 Feb 2025, and 2024-13-01") == {"2024-02-29"}


def test_amounts_recognize_currency_on_either_side_and_unmarked_long_scales():
    assert money_in("EUR 5, 6 euros, 7 million, 8 items") == {5, 6, 7_000_000}


def test_only_numeric_euro_fields_ground_money_in_nested_tool_rows():
    tool = {"rows": [{"flag_eur": True, "count": 10, "cap_eur": 200}]}
    assert ungrounded_figures("EUR 1, EUR 10, EUR 201 and EUR 201.01", [], [tool]) == [
        "EUR 1", "EUR 10", "EUR 201.01"]


def test_cap_percentage_belongs_to_the_cap_and_not_an_intervening_turnover():
    assert cap_pairs("EUR 15m or, for turnover over EUR 100m, 3%") == {(15_000_000, 3)}


def test_misattribution_names_the_cap_and_only_recognized_articles():
    answer = "Article 5 and Article 99(3), see Article 2: EUR 15m or 3%."
    assert tier_misattributions(answer) == [
        "fine cap 'EUR 15,000,000 or 3%' is not the tier for Article 5, Article 99(3)"]
    assert tier_misattributions("Article 5: EUR 1m or 3%.") == []
    assert tier_misattributions("Article 99(3): EUR 35m or 7%.") == []


@pytest.mark.parametrize(("quote", "expected"), [
    ("report all breach", True), ("report all", False),
    ("report all ... breaches promptly", True), ("report all ... promptly", False),
    ("", False),
])
def test_quotes_starting_at_the_first_word_and_adjacent_elisions(quote, expected):
    assert quote_found(quote, "Report all breaches promptly") is expected


def test_only_followup_claims_are_bulleted():
    assert render_claims([]) == "The sources retrieved do not support an answer to this question."
    lead = {"source": "Art. 1", "text": "In scope."}
    assert render_claims([lead]) == "In scope. [Art. 1]"
    followup = {"source": "Art. 2", "text": "A condition applies."}
    assert render_claims([lead, followup]) == "In scope. [Art. 1]\n\n- A condition applies. [Art. 2]"


def test_conditions_require_a_third_of_the_distinct_content_terms():
    assert dropped_conditions("unless red fox tracks: the exception", "fox") == []
    assert dropped_conditions("unless red fox: the exception", "no evidence") == ["unless red fox"]
    assert dropped_conditions("unless red: the exception", "no evidence") == []


def test_exception_lead_needs_a_locatable_item_of_at_least_three_words():
    source = "Unless authorised for the following:\n(a) aid victims promptly."
    assert exception_context("aid victims promptly", source) == "Unless authorised for the following:"
    assert exception_context("aid victims", source) is None
    assert exception_context("notify victims promptly", source) is None


def test_latest_exception_qualifies_an_otherwise_applicable_rule():
    lead = "Exceptions shall apply unless authorised for the following"
    assert exception_context("record suspect identity", lead + ": record suspect identity") == lead + ":"


@pytest.mark.parametrize("paragraph", ["2", "4"])
def test_amended_operator_obligations_use_the_operator_cap(paragraph):
    provision = f"Article 25({paragraph})"
    assert tier_misattributions(f"{provision}: EUR 35m or 7%.") == [
        f"fine cap 'EUR 35,000,000 or 7%' is not the tier for {provision}"]
    assert tier_misattributions(f"{provision}: EUR 15m or 3%.") == []
    assert tier_misattributions("Article 25(1): EUR 35m or 7%.") == []


def test_exception_lead_marks_only_omitted_source_text():
    lead = ("Unless the competent authority has independently verified the identity of the "
            "applicant, established a lawful basis for processing the records and obtained "
            "written approval from the designated officer, it may only review")
    item = "the following records"
    source = f"{lead}: {item}"
    assert exception_context(item, source) == lead + ":"
    assert exception_context(item, "Scope — " + source) == "…" + lead + ":"


@pytest.mark.parametrize(("text", "expected"), [
    # Article 101 puts the rate first
    ("up to 3% of its annual total worldwide turnover in the preceding financial year "
     "or EUR 15 000 000, whichever is higher", {(15_000_000, 3)}),
    ("turnover above EUR 100m, fines up to 3% or EUR 15m", {(15_000_000, 3)}),
    # two tiers in one sentence, rate first: EUR 35m must not pair with 3%
    ("7% or EUR 35m, and 3% or EUR 15m", {(35_000_000, 7), (15_000_000, 3)}),
    # two tiers, amount first: 7% must not pair with EUR 15m
    ("EUR 35m or 7%, or EUR 15m or 3%", {(35_000_000, 7), (15_000_000, 3)}),
    ("EUR 35m and 7% of turnover", {(35_000_000, 7)}),
])
def test_cap_pairs_in_either_order_without_pairing_across_tiers(text, expected):
    assert cap_pairs(text) == expected


def test_sentences_do_not_end_at_legal_abbreviations():
    from aiact.grounding import drop_ungrounded
    answer = "Under Reg. (EU) 2024/1689 the cap is EUR 9m. See Annex VIII Sec. B for details."
    new, removed = drop_ungrounded(answer, {("money", 9_000_000.0)})
    assert new == "See Annex VIII Sec. B for details."
    assert removed == ["EUR 9,000,000"]
