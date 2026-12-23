"""Rules of the main graph's nodes, one at a time, with a stub model and no index. Most cases
pin a line that mutation testing could change without failing the end-to-end tests."""

from datetime import date

import pytest

from aiact.config import get_settings
from aiact.graph import main_graph, nodes, planning, verification
from aiact.graph.state import Claim, Draft, Plan, SearchStep, Subtask, Verdict
from aiact.graph.verification import CodeChecks

LABEL = "AI Act Article 99"
TEXT = "4. Operators pay up to EUR 15 000 000 or 3 % of turnover."


class Stub:
    """Returns `answers` by schema name, else the caller's fallback, and keeps the prompts."""

    def __init__(self, **answers):
        self.answers, self.prompts = answers, []

    async def structured(self, system, user, schema, fallback=None, **_):
        self.prompts.append(user)
        return self.answers.get(schema.__name__, fallback)

    async def text(self, system, user, **_):
        self.prompts.append(user)
        return f"Up to EUR 15 000 000 [{LABEL}]."


@pytest.fixture
def stub(monkeypatch):
    def install(**answers):
        llm = Stub(**answers)
        monkeypatch.setattr(nodes, "get_llm", lambda: llm)
        return llm
    return install


@pytest.fixture(autouse=True)
def no_index(monkeypatch):
    monkeypatch.setattr(verification, "_full_text", lambda label: None)


def _search(text=TEXT):
    return {"id": 0, "kind": "search", "query": "q", "output": {"passages": [
        {"id": "p", "citation": LABEL, "title": "", "doc_type": "article", "text": text}]}}


def _state(**extra):
    return {"question": "What can operators pay?", "today": "2026-12-08", "results": [_search()],
            "answer": f"Up to EUR 15 000 000 [{LABEL}].", "citations": [LABEL], **extra}


def _claim(**extra):
    return {"source": LABEL, "quote": "up to EUR 15 000 000", "text": "Up to EUR 15 000 000.",
            "source_valid": True, "quote_found": True, "dropped_conditions": [],
            "exception_lead": None, **extra}


# --------------------------------------------------------------------------- routing


def test_fan_out_numbers_tasks_after_the_existing_results():
    state = {"question": "q", "today": "2026-12-08", "plan": [{"kind": "search"}] * 2}
    first = [s.arg for s in main_graph.fan_out(state)]
    assert [(a["id"], a["round"]) for a in first] == [(0, 0), (1, 0)]
    later = main_graph.fan_out({**state, "round": 1, "results": [{"id": 3}, {"id": 1}]})
    assert [(s.arg["id"], s.arg["round"]) for s in later] == [(4, 1), (5, 1)]


# --------------------------------------------------------------------------- guard and planner


async def test_guard_lets_the_question_through_when_the_model_gives_no_decision(stub):
    stub()
    assert (await nodes.guard({"question": "Hello?"}))["in_scope"]


async def test_date_comes_from_the_request_then_the_settings_then_the_clock(stub, monkeypatch):
    stub()
    monkeypatch.setattr(get_settings(), "today", None)
    assert (await nodes.guard({"question": "q", "today": "2025-01-02"}))["today"] == "2025-01-02"
    assert (await nodes.guard({"question": "q"}))["today"] == date.today().isoformat()
    monkeypatch.setattr(get_settings(), "today", "2024-03-04")
    assert (await nodes.guard({"question": "q"}))["today"] == "2024-03-04"


@pytest.mark.parametrize(("enabled", "action", "searches"), [
    (True, None, ["fines"]), (False, None, []), (True, "replan", [])])
async def test_question_search_is_added_to_the_first_plan_only(stub, monkeypatch, enabled, action, searches):
    monkeypatch.setattr(get_settings(), "question_search", enabled)
    stub(Plan=Plan(subtasks=[SearchStep(kind="search", query="operator tier")]))
    out = await nodes.planner({"question": "fines", "today": "2026-12-08",
                               "verdict": {"action": action} if action else {}})
    assert [t["query"] for t in out["plan"]] == ["operator tier", *searches]
    # the trace lists only the arguments that are set
    assert out["trace"][0]["detail"]["subtasks"][0] == {"kind": "search", "query": "operator tier"}


@pytest.mark.parametrize("amount", ["€5000000", "5000000 EUR", "5 million"])
def test_turnover_in_other_wording_needs_a_matching_amount(amount):
    text = f"Our revenue hit {amount}."
    assert planning.parse_turnover(text, 5e6) == 5e6
    assert planning.parse_turnover(text, 6e6) is None
    assert planning.parse_turnover(text) is None
    assert planning.parse_turnover(f"The cap is {amount}.", 5e6) is None  # not a turnover


def test_subtask_key_is_the_sorted_arguments():
    """Saved runs store these keys, and a replan compares them."""
    fine = Subtask(kind="fine", query="ignored", violation_type="operator_obligation",
                   company_size="sme", annual_turnover_eur=5e6)
    assert planning.subtask_key(fine) == (
        'fine:{"annual_turnover_eur": 5000000.0, "company_size": "sme", '
        '"violation_type": "operator_obligation"}')
    assert planning.subtask_key(Subtask(kind="search", query=" A b ")) == "search:a b"


# --------------------------------------------------------------------------- execute


async def test_fine_with_a_missing_fact_returns_every_tier():
    st = Subtask(kind="fine", violation_type="operator_obligation")
    out = await nodes.run_subtask({"question": "q", "today": "2026-12-08", "round": 0, "id": 0,
                                   "subtask": st.model_dump()}, {})
    (result,) = out["results"]
    assert "error" not in result and "max_fine_eur" not in result["output"]
    assert result["args"] == st.model_dump(exclude_none=True)
    assert None not in result["args"].values()


async def test_search_without_hits_is_an_empty_result(monkeypatch):
    async def nothing(*_):
        return {}

    monkeypatch.setattr(nodes.rag_graph, "ainvoke", nothing)
    out = await nodes.run_subtask({"question": "q", "today": "2026-12-08", "round": 0, "id": 0,
                                   "subtask": {"kind": "search", "query": "q"}}, {})
    assert out["results"][0]["output"] == {"passages": [], "query": None, "retries": 0, "grading": None}


def _fine(rnd=None, output=None, **extra):
    r = {"kind": "fine", "output": {"max_fine_eur": 1.0} if output is None else output, **extra}
    return r if rnd is None else {**r, "round": rnd}


def test_a_replanned_fine_replaces_the_earlier_one():
    old, new = _fine(), _fine(1)  # a result without a round belongs to round 0
    assert nodes._current_results([old, new]) == [new]


@pytest.mark.parametrize("results", [
    [_fine(), _fine(0)],  # two fines of one plan are a comparison
    [_fine(0, output={"tiers": []}), _fine(1)],  # the tier overview is not a calculation
    [_fine(0, error="failed"), _fine(1)],
    [_fine(0, args={"violation_type": "gpai_provider"}), _fine(1)],  # another legal basis
])
def test_other_fines_are_all_kept(results):
    assert nodes._current_results(results) == results


@pytest.mark.parametrize(("results", "next_id"), [([], 0), ([{**_search(), "id": 3}], 4)])
async def test_completion_continues_the_numbering(monkeypatch, results, next_id):
    seen = []

    def complete(store, question, results, first_id, rnd):
        seen.append((first_id, rnd))
        return [], {}

    monkeypatch.setattr(get_settings(), "complete_evidence", True)
    monkeypatch.setattr(nodes, "get_store", lambda: None)
    monkeypatch.setattr(nodes, "complete", complete)
    await nodes.complete_evidence({"question": "q", "results": results})
    assert seen == [(next_id, 0)]


# --------------------------------------------------------------------------- synthesize


@pytest.mark.parametrize(("problems", "carried"), [([], 0), (["wrong figure"], 1)])
async def test_a_replan_passes_on_only_real_problems(stub, problems, carried):
    llm = stub()
    out = await nodes.synthesizer(_state(grounded=False, claims=[_claim()], verdict={
        "action": "replan", "unsupported_claims": problems}))
    assert out["trace"][0]["detail"]["carried_problems"] == carried
    assert ("fact checker" in llm.prompts[0]) is bool(problems)
    assert (f"\n1. [{LABEL}] quote:" in llm.prompts[0]) is bool(problems)


async def test_claims_with_a_context_problem_are_counted(stub, monkeypatch):
    stub(Draft=Draft(claims=[Claim(source=LABEL, quote="up to", text="Up to EUR 15 000 000.")]))
    checked = [_claim(), _claim(dropped_conditions=["if so"]), _claim(exception_lead="except")]
    monkeypatch.setattr(nodes, "check_claims", lambda raw, labels: checked)
    out = await nodes.synthesizer(_state(grounded=True))
    assert out["trace"][0]["detail"]["context_flags"] == 2


# --------------------------------------------------------------------------- verify


async def test_checker_sees_numbered_claims(stub):
    llm = stub(Verdict=Verdict(grounded=True))
    out = await nodes.verifier(_state(claims=[_claim()], grounded=True))
    assert f"ANSWER:\n1. Up to EUR 15 000 000. [{LABEL}]" in llm.prompts[0]
    assert out["verdict"]["action"] == "accept" and "answer" not in out


async def test_answer_says_when_the_model_check_was_unavailable(stub):
    stub()  # no usable verdict
    out = await nodes.verifier(_state())
    assert out["verdict"]["action"] == "accept" and not out["verdict"]["llm_checked"]
    assert out["answer"].startswith("Up to") and "claim check was unavailable" in out["answer"]


def test_claims_are_checked_against_the_full_provision(monkeypatch):
    read = []

    def context(quote, text, provision):
        read.append(provision)
        return {"dropped_conditions": [], "exception_lead": None}

    monkeypatch.setattr(verification, "claim_context_problems", context)
    claims = [{"source": f"{LABEL}(4)", "quote": "Operators pay up to", "text": "t"},
              {"source": "AI Act Article 7", "quote": "Operators pay up to", "text": "t"}]
    known, unknown = verification.check_claims(claims, {LABEL: TEXT})
    assert known["source"] == LABEL and known["quote_found"]
    assert unknown["source"] == "AI Act Article 7" and not unknown["source_valid"]
    monkeypatch.setattr(verification, "_full_text", lambda label: "whole article")
    verification.check_claims(claims[:1], {LABEL: TEXT})
    assert read == [TEXT, "whole article"]  # the retrieved text only without an index


def test_tool_outputs_skip_searches_and_failed_tools():
    fine = {"kind": "fine", "output": {"max_fine_eur": 1.0}}
    failed = {"kind": "deadline", "output": None}
    assert verification.tool_outputs([_search(), fine, failed]) == [fine["output"], {}]


def test_merge_verdict_without_problems():
    clean = CodeChecks([], [], set())
    assert verification.merge_verdict(None, clean, [], {LABEL: TEXT})["grounded"]
    finding = Verdict(grounded=True, missing_evidence="3: the SMC rule")
    # numbered claims exist only in claims mode; elsewhere the text is missing evidence
    v = verification.merge_verdict(finding, clean, [], {LABEL: TEXT})
    assert v["missing_evidence"] == "3: the SMC rule" and not v["unsupported_claims"]
    v = verification.merge_verdict(finding, clean, [_claim()], {LABEL: TEXT})
    assert not v["missing_evidence"] and v["unsupported_claims"] == ["3: the SMC rule"]


def _verdict(**extra):
    return {"unsupported_claims": [], "missing_evidence": "", "code_problems": [], **extra}


def test_final_answer_drops_only_the_claims_that_failed():
    invented = _claim(text="Turnover above EUR 7 000 000 counts.")
    with_tool = _claim(text="The fine is EUR 400 000, not EUR 7 000 000.")
    exception = _claim(text="Exceptions are the rule.", exception_lead="shall not apply")
    ungrounded = verification.figures_in(invented["text"])
    out = verification.finalize_unverified(
        "x", [_claim(), invented, with_tool, exception], _verdict(), ungrounded,
        [{"explanation": "maximum EUR 400 000"}])
    assert [c["text"] for c in out["claims"]] == [_claim()["text"], with_tool["text"]]


@pytest.mark.parametrize(("verdict", "warning"), [
    (_verdict(missing_evidence="the SMC rule"), "sources: the SMC rule"),
    (_verdict(unsupported_claims=["a"], missing_evidence="b"), "sources: a"),
    (_verdict(), "the claim checker did not confirm the answer"),
    (_verdict(code_problems=["removed above"]), None),  # what the code found is gone
])
def test_final_warning_names_what_is_left(verdict, warning):
    answer = verification.finalize_unverified("Fine.", [], verdict, set(), [])["answer"]
    assert answer.endswith(warning) if warning else answer == "Fine."
