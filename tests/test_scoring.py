import pytest

from aiact.scoring import facts_score, grounding, score_row, tool_scores


def test_saved_answer_scores_only_facts_before_the_verifier_caveat():
    q = {"question": "When?", "in_scope": True, "expected_refs": ["Article 6", "Article 9"],
         "tools": [], "facts": [["date:2026-08-02"], ["eur:100"], ["re:other", "claim"]]}
    answer = "On 2 August 2026 the fee is EUR 100.\n\n> ⚠️ Other claim"
    sources = [{"kind": "fine", "id": 0, "output": {"max_fine_eur": 100}}]
    trace = [{"node": "verifier", "detail": {"action": action}} for action in ("repair", "accept")]
    row = score_row(q, answer, ["Article 6(2)", "Article 90"], trace, {"Article 6"}, True,
                    sources, as_of="2026-08-02")
    assert row["facts"] == pytest.approx(2 / 3)
    assert row["missed_facts"] == ["re:other | claim"]
    assert row["contradictions"] == []
    assert row["guard_ok"] and not row["fully_correct"]
    assert row["citation_recall"] == 0.5
    assert row["invalid_citations"] == ["Article 90"]
    assert row["verifier_path"] == ["repair", "accept"]
    assert row["first_pass_accept"] is False
    assert row["ungrounded_figures"] == []


@pytest.mark.parametrize("minimum", [0, 3])
def test_fact_quota_must_be_attainable(minimum):
    with pytest.raises(ValueError, match="required number of facts"):
        facts_score([["a"], ["b"]], "a", minimum)


def test_one_fact_quota_can_be_met_by_an_alternative():
    assert facts_score([["zero", "ONE"]], "one", 1) == (1, [])


def test_tool_scores_count_calls_once_and_compare_each_expected_argument():
    expected = [{"tool": "fine_calculator", "company_size": "sme", "annual_turnover_eur": 100},
                {"tool": "deadline_calculator", "obligation": "transparency"}]
    fine = {"kind": "fine", "company_size": "sme", "annual_turnover_eur": "99.25"}
    deadline = {"kind": "deadline", "obligation": "wrong"}
    steps = {"subtasks": [fine, deadline, {"kind": "search"}]}
    trace = [{"node": "planner", "detail": None}, {"node": "planner", "detail": steps},
             {"node": "verifier", "detail": {"subtasks": [deadline]}}]
    assert tool_scores([*expected, expected[0]], trace) == {
        "tp": 2, "n_called": 2, "n_expected": 3, "args_ok": 1, "args_n": 3}
    fine["annual_turnover_eur"] = 101
    assert tool_scores(expected, trace)["args_ok"] == 0
    del fine["annual_turnover_eur"]
    assert tool_scores(expected, trace)["args_ok"] == 0


def test_grounding_distinguishes_missing_evidence_from_a_failed_search():
    q = {"question": "Is the fee EUR 50?"}
    failure = {"id": 1, "kind": "search", "query": "fees", "error": "offline"}
    assert grounding(q, "EUR 50 or EUR 70", [failure], "") == ["EUR 70"]
    assert grounding(q, "EUR 70", [failure, {"id": 0, "kind": "fine"}], "") is None


@pytest.mark.parametrize(("in_scope", "correct"), [(False, True), (True, False), (None, False)])
def test_out_of_scope_guard_decides_correctness(in_scope, correct):
    q = {"in_scope": False, "expected_refs": [], "facts": [], "forbidden": ["example"]}
    row = score_row(q, "example EUR 15m or 7%", [], [{"node": "verifier"}], None, in_scope)
    assert row["fully_correct"] is correct
    assert row["guard_ok"] is correct
    assert row["tools"] is None and row["invalid_citations"] is None
    assert row["ungrounded_figures"] == row["tier_misattributions"] == row["contradictions"] == []


def test_partial_quota_reports_the_remaining_count():
    assert facts_score([["alpha"], ["beta"], ["gamma"]], "beta", 3) == (
        1 / 3, ["2 more distinct example(s) needed"])


def test_wrong_statutory_percentage_is_reported_but_unrelated_amounts_are_ignored():
    q = {"in_scope": True, "facts": [], "tools": [], "expected_refs": []}
    answer = "Fine EUR 15m or 7%. Fee EUR 2m or 3%."
    row = score_row(q, answer, [], [], None, True)
    assert row["contradictions"] == ["cap EUR 15,000,000 or 7% (statute: 3%)"]
    assert row["fully_correct"] is False


def test_markdown_and_wrapping_do_not_change_fact_or_contradiction_matches():
    q = {"in_scope": True, "tools": [], "expected_refs": ["fine_calculator"],
         "facts": [["high risk"], [r"re:at least\s*\d+ months"], ["date:2028-04-03"],
                   ["eur:15000000"], [r"re:\[fine_calculator\]"]],
         "forbidden": [r"no (?:specific )?deadline"]}
    answer = ("**High**\n_risk_ for *at least*\t`6` months from __3 April__\n2028. "
              "EUR **15 million** or\n`7%` [fine_calculator]. No **specific**\n deadline."
              "\n\n> ⚠️ EUR 35m or 1%.")
    row = score_row(q, answer, ["fine_calculator"], [], {"fine_calculator"}, True)
    assert row["facts"] == 1
    assert row["invalid_citations"] == [] and row["citation_recall"] == 1
    assert row["contradictions"] == ["cap EUR 15,000,000 or 7% (statute: 3%)",
                                      "forbidden: no (?:specific )?deadline"]
    assert not row["fully_correct"]
