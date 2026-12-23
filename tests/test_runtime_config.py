"""Runtime configuration: validation, apply, reset (no model, no index)."""

import pytest

from aiact import runtime_config as rc
from aiact.config import get_settings
from aiact.graph import prompts


@pytest.fixture(autouse=True)
def _reset():
    yield
    rc.reset()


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


def test_config_api_and_guide(monkeypatch):
    from aiact.config import base_settings
    monkeypatch.setattr(base_settings(), "allow_runtime_config", True)
    from fastapi.testclient import TestClient

    from aiact.api.server import SITE, app

    c = TestClient(app)  # no lifespan: no model or index needed
    assert c.get("/config").json()["prompts"]["GUARD"]["node"] == "guard"
    assert c.put("/config", json={"settings": {"max_subtasks": "--2"}}).status_code == 422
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
    assert rc.snapshot()["changes"] == ["max_revisions", "GUARD"]


def test_chat_reports_revision_and_works_after_a_change(monkeypatch):
    from aiact.config import base_settings
    monkeypatch.setattr(base_settings(), "allow_runtime_config", True)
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
    assert c.post("/chat", json={"question": "AI Act", "today": "yesterday"}).status_code == 422
    assert any(e["type"] == "step" and e["graph"] == "rag" and e["branch"] for e in lines)
    final = lines[-1]
    assert final["type"] == "final" and final["answer"]
    assert final["answer_mode"] == ("claims" if final["grounded"] else "free_text")
    assert final["config_revision"] == c.get("/config").json()["revision"] and final["config_changes"] == ["max_revisions"]


def test_health_requires_a_populated_index(monkeypatch):
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    from aiact.api import server

    client = TestClient(server.app)
    for count, status in [(0, 503), (4, 200)]:
        monkeypatch.setattr(server, "get_store", lambda n=count: SimpleNamespace(count=lambda: n))
        response = client.get("/health")
        assert response.status_code == status and response.json()["llm"] == "dummy"


def test_runtime_config_is_disabled_by_default(monkeypatch):
    from aiact.config import Settings
    monkeypatch.delenv('ALLOW_RUNTIME_CONFIG', raising=False)
    assert Settings(_env_file=None).allow_runtime_config is False


def test_config_writes_require_optional_token(monkeypatch):
    from fastapi.testclient import TestClient
    from pydantic import SecretStr

    from aiact.api.server import app
    from aiact.config import base_settings
    monkeypatch.setattr(base_settings(), 'allow_runtime_config', True)
    monkeypatch.setattr(base_settings(), 'runtime_config_token', SecretStr('test-only-secret'))
    client = TestClient(app)
    assert client.get('/config').status_code == 200
    assert 'test-only-secret' not in client.get('/config').text
    for method, path in [('put', '/config'), ('post', '/config/reset')]:
        request = getattr(client, method)
        assert request(path, json={}).status_code == 401
        assert request(path, json={}, headers={'Authorization': 'Bearer wrong'}).status_code == 401
        assert request(path, json={}, headers={'Authorization': 'Bearer test-only-secret'}).status_code == 200
    monkeypatch.setattr(base_settings(), 'allow_runtime_config', False)
    assert client.post('/config/reset', headers={'Authorization': 'Bearer test-only-secret'}).status_code == 403


@pytest.mark.parametrize(('key', 'value'), [
    ('GRADE_MODE', 'unknown'), ('RERANK_K', '11'), ('RETRIEVE_K', '1'),
    ('LLM_TEMPERATURE', '2'), ('RERANK_FLOOR', 'nan'), ('MAX_SUBTASKS', '0'),
])
def test_invalid_environment_is_rejected_at_startup(monkeypatch, key, value):
    from pydantic import ValidationError

    from aiact.config import Settings
    monkeypatch.setenv(key, value)
    with pytest.raises(ValidationError, match=key.lower()):
        Settings(_env_file=None)


def test_final_event_reports_the_mode_the_writer_really_used():
    from aiact.api.server import _answer_mode
    synth = {"node": "synthesizer", "graph": "main"}
    assert _answer_mode([]) is None
    assert _answer_mode([{**synth, "detail": {"mode": "claims"}}]) == "claims"
    # claims asked for, writer fell back to free text, then a repair pass in claims mode
    fallback = {**synth, "detail": {"grounded": True, "claims_fallback": True}}
    assert _answer_mode([fallback]) == "free_text"
    assert _answer_mode([fallback, {**synth, "detail": {"mode": "claims"}}]) == "claims"


def test_question_search_and_guard_terms_are_runtime_settings():
    # inverted, not False: the environment may already have switched one off
    new = {k: not getattr(get_settings(), k) for k in ("question_search", "guard_act_terms")}
    assert set(rc.apply(new)) == set(new)
    assert {k: getattr(get_settings(), k) for k in new} == new
    shown = rc.snapshot()
    assert {k: shown["settings"][k]["value"] for k in new} == new
    assert set(shown["changes"]) == set(new)
