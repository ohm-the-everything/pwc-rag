"""Runtime configuration: validation, apply, reset (no model, no index)."""

import pytest

from aiact import runtime_config as rc
from aiact.config import get_settings
from aiact.graph import prompts


@pytest.fixture(autouse=True)
def _reset():
    yield
    rc.reset()


def test_snapshot_lists_prompts_and_settings():
    snap = rc.snapshot()
    assert {"PLANNER", "SYNTHESIZER", "VERIFIER"} <= set(snap["prompts"])
    assert snap["prompts"]["PLANNER"]["placeholders"] == ["obligations", "today"]
    assert snap["settings"]["grade_mode"]["value"] == get_settings().grade_mode


def test_apply_and_reset():
    changed = rc.apply({"grade_mode": "off", "max_revisions": "0"},
                       {"GUARD": "Always in scope."})
    assert set(changed) == {"grade_mode", "max_revisions", "GUARD"}
    assert get_settings().max_revisions == 0 and prompts.GUARD == "Always in scope."
    rc.reset()
    assert get_settings().grade_mode == rc._DEFAULT_SETTINGS["grade_mode"]
    assert prompts.DEFAULTS["GUARD"] == prompts.GUARD


@pytest.mark.parametrize("settings,prompt_texts,msg", [
    ({"grade_mode": "magic"}, {}, "must be one of"),
    ({"max_subtasks": 9}, {}, "between"),
    ({"nope": 1}, {}, "unknown keys"),
    ({}, {"PLANNER": "Plan it. Today is {today}."}, "missing placeholder"),
    ({}, {"REPLAN": "{feedback} {done} {x}"}, "unknown placeholder"),
    ({}, {"SYNTHESIZER": "Today is {today"}, "malformed braces"),
    ({}, {"SYNTHESIZER": "Today is {today!r}"}, "unsupported placeholder"),
    ({}, {"PLANNER": "{obligations} {today:>10}"}, "unsupported placeholder"),
    ({}, {"REPLAN": "{feedback} {done} {0}"}, "unsupported placeholder"),
    ({}, {"VERIFIER": "  "}, "empty"),
    ({"use_reranker": "maybe"}, {}, "true or false"),
    ({"max_subtasks": 2.5}, {}, "whole number"),
    ({"llm_temperature": "hot"}, {}, "a number"),
])
def test_invalid_changes_are_rejected_atomically(settings, prompt_texts, msg):
    before = (get_settings().grade_mode, prompts.PLANNER)
    with pytest.raises(rc.ConfigError, match=msg):
        rc.apply({**settings, "rerank_k": 3}, prompt_texts)
    assert (get_settings().grade_mode, prompts.PLANNER) == before
    assert get_settings().rerank_k == rc._DEFAULT_SETTINGS["rerank_k"]


def test_config_api_and_guide():
    from fastapi.testclient import TestClient

    from aiact.api.server import SITE, app

    c = TestClient(app)  # no lifespan: no model or index needed
    assert c.get("/config").json()["prompts"]["GUARD"]["node"] == "guard"
    r = c.put("/config", json={"settings": {"grade_mode": "nope"}})
    assert r.status_code == 422 and "must be one of" in r.json()["detail"]
    r = c.put("/config", json={"settings": {"max_revisions": 0}})
    assert r.json()["changed"] == ["max_revisions"]
    assert c.post("/config/reset").json()["settings"]["max_revisions"]["value"] == 1
    get_settings().allow_runtime_config = False
    try:
        assert c.put("/config", json={}).status_code == 403
    finally:
        get_settings().allow_runtime_config = True
    if SITE.is_dir():
        assert "mental model" in c.get("/guide/").text


def test_ui_scenarios_are_valid():
    """ui/scenarios.yaml parses, and every scenario has what the Test bench and the
    scorer need; expected tool calls name real tools and obligations."""
    from pathlib import Path
    from typing import get_args

    import yaml

    from aiact.tools.deadlines import Obligation

    data = yaml.safe_load((Path(__file__).parents[1] / "ui" / "scenarios.yaml").read_text())
    ids = [s["id"] for s in data["scenarios"]]
    assert len(ids) == len(set(ids)) and data["as_of"]
    for s in data["scenarios"]:
        assert {"title", "question", "category", "in_scope", "expected_refs", "tools", "facts"} <= set(s)
        for t in s["tools"]:
            assert t["tool"] in ("fine_calculator", "deadline_calculator")
            if t["tool"] == "deadline_calculator":
                assert t["obligation"] in get_args(Obligation)


def test_verbatim_prompts_may_contain_braces():
    # GUARD is sent as-is (never formatted), so JSON-like braces are fine there
    assert rc.apply({}, {"GUARD": 'Answer like {"in_scope": true}.'}) == ["GUARD"]


async def test_a_request_keeps_its_revision():
    """A request binds the revision it started with; a change made meanwhile applies only
    to later requests (contexts are copied into tasks, as in the API)."""
    import asyncio

    seen = {}

    async def request(name, started, release):
        rc.bind_live()
        started.set()
        await release.wait()
        seen[name] = (get_settings().max_revisions, prompts.GUARD[:6])

    s1, r1 = asyncio.Event(), asyncio.Event()
    t1 = asyncio.create_task(request("before", s1, r1))
    await s1.wait()
    rc.apply({"max_revisions": 0}, {"GUARD": "Edited guard."})  # while t1 is running
    s2, r2 = asyncio.Event(), asyncio.Event()
    t2 = asyncio.create_task(request("after", s2, r2))
    await s2.wait()
    r1.set()
    r2.set()
    await asyncio.gather(t1, t2)
    assert seen["before"] == (1, prompts.DEFAULTS["GUARD"][:6])
    assert seen["after"] == (0, "Edited")
    assert rc.live().changes == ("max_revisions", "GUARD")


def test_chat_reports_revision_and_works_after_a_change(monkeypatch):
    import json

    from fastapi.testclient import TestClient
    from test_graph import FakeStore

    from aiact.api.server import app
    from aiact.graph import rag_subgraph

    monkeypatch.setattr(rag_subgraph, "get_store", lambda: FakeStore())
    c = TestClient(app)
    assert c.put("/config", json={"settings": {"max_revisions": 0}}).status_code == 200
    lines = [json.loads(x) for x in c.post("/chat", json={
        "question": "Is a CV-screening tool high-risk?", "today": "2026-12-08"}).iter_lines() if x]
    final = lines[-1]
    assert final["type"] == "final" and final["answer"]
    assert final["config_revision"] == rc.live().id and final["config_changes"] == ["max_revisions"]
