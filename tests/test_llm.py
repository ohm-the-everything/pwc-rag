"""Tests for OpenAILLM (MockTransport), get_llm() dispatch/caching, and backend config."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from aiact import config, runtime_config
from aiact import llm as llm_mod
from aiact.config import Settings
from aiact.graph.state import Draft, Grades, GuardDecision, Plan, Rewrite, Verdict
from aiact.llm import (
    TRUNCATED_NOTE,
    DummyLLM,
    OllamaLLM,
    OpenAILLM,
    get_llm,
    had_truncated_call,
    start_recording,
)


def _chat_reply(content: str, finish_reason: str = "stop", prompt_tokens: int = 42,
                completion_tokens: int = 17) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": content}, "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
        },
    )


async def test_openai_structured_payload_and_stats():
    seen: list[tuple[httpx.Request, dict]] = []
    replies = {
        "GuardDecision": {"in_scope": True},
        "Plan": {"subtasks": [{"kind": "search", "query": "prohibited AI practices"}]},
        "Grades": {"relevant": [1, 3]},
        "Rewrite": {"query": "EU AI Act Article 5 prohibitions"},
        "Draft": {
            "claims": [{
                "source": "AI Act Article 5",
                "quote": "Social scoring is prohibited under the regulation.",
                "text": "Social scoring is prohibited.",
            }],
            "not_covered": "",
        },
        "Verdict": {"grounded": True, "unsupported_claims": [], "missing_evidence": ""},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append((request, body))
        name = body["response_format"]["json_schema"]["name"]
        return _chat_reply(json.dumps(replies[name]), prompt_tokens=100, completion_tokens=25)

    s = Settings(_env_file=None, llm_backend="openai", openai_base_url="http://localhost:8000/v1/")
    client = OpenAILLM(s, transport=httpx.MockTransport(handler))
    assert client.name == "openai:Qwen/Qwen3.5-9B"

    calls = start_recording()
    schemas = (GuardDecision, Plan, Grades, Rewrite, Draft, Verdict)
    for schema in schemas:
        out = await client.structured("sys", "usr", schema)
        assert isinstance(out, schema)

    assert len(seen) == len(schemas)
    assert len(calls) == len(schemas)
    for (req, body), schema, st in zip(seen, schemas, calls, strict=True):
        assert str(req.url) == "http://localhost:8000/v1/chat/completions"
        assert req.headers["user-agent"] == "eval-client/1.0"
        assert "authorization" not in req.headers
        assert body["temperature"] == 0.0 and body["seed"] == 0
        assert body["max_tokens"] == (2048 if schema is Draft else 1024)
        assert body["response_format"]["type"] == "json_schema"
        assert "strict" not in body["response_format"]["json_schema"]
        assert body["chat_template_kwargs"] == {"enable_thinking": False}
        assert st.prompt_tokens == 100
        assert st.completion_tokens == 25
        assert st.stop_reason == "stop"
        assert st.overhead_s == 0.0
        assert st.prompt_eval_s == 0.0 and st.eval_s == 0.0 and st.load_s == 0.0
        assert st.valid is True

    # With API key and non-zero temperature: Authorization header sent, seed omitted.
    authed_seen: list[tuple[httpx.Request, dict]] = []

    def authed_handler(request: httpx.Request) -> httpx.Response:
        authed_seen.append((request, json.loads(request.content)))
        return _chat_reply('{"in_scope": false}')

    s2 = Settings(
        _env_file=None,
        llm_backend="openai",
        openai_api_key=SecretStr("sk-test-token"),
        llm_temperature=0.5,
    )
    authed_client = OpenAILLM(s2, transport=httpx.MockTransport(authed_handler))
    res = await authed_client.structured("sys", "usr", GuardDecision)
    assert res.in_scope is False
    req, body = authed_seen[0]
    assert req.headers["authorization"] == "Bearer sk-test-token"
    assert body["temperature"] == 0.5 and "seed" not in body


async def test_openai_structured_retry_and_fallback():
    responses = iter([
        _chat_reply("not json"),
        _chat_reply('{"in_scope": true}'),
        _chat_reply("still not json"),
        _chat_reply("{broken"),
        _chat_reply("bad 1"),
        _chat_reply("bad 2"),
    ])
    client = OpenAILLM(
        Settings(_env_file=None, llm_backend="openai"),
        transport=httpx.MockTransport(lambda _req: next(responses)),
    )

    calls = start_recording()
    ok = await client.structured("sys", "usr", GuardDecision)
    assert ok.in_scope is True
    assert [c.valid for c in calls] == [False, True]

    calls = start_recording()
    fb = GuardDecision(in_scope=False)
    assert await client.structured("sys", "usr", GuardDecision, fallback=fb) is fb
    assert [c.valid for c in calls] == [False, False]

    calls = start_recording()
    with pytest.raises(ValidationError):
        await client.structured("sys", "usr", GuardDecision)
    assert [c.valid for c in calls] == [False, False]


async def test_openai_text_truncation_and_had_truncated_call():
    responses = iter([
        _chat_reply("  First complete sentence. Unfinished tail  ", finish_reason="length"),
        _chat_reply("  Clean complete answer.  ", finish_reason="stop"),
        _chat_reply('{"claims": [', finish_reason="length"),
        _chat_reply('{"claims": [', finish_reason="length"),
    ])
    client = OpenAILLM(
        Settings(_env_file=None, llm_backend="openai"),
        transport=httpx.MockTransport(lambda _req: next(responses)),
    )

    start_recording()
    truncated = await client.text("sys", "usr")
    assert truncated == "First complete sentence." + TRUNCATED_NOTE

    clean = await client.text("sys", "usr")
    assert clean == "Clean complete answer."

    start_recording()
    assert await client.structured("sys", "usr", Draft, fallback=None) is None
    assert had_truncated_call(Draft) is True


def test_get_llm_dispatch_cache_and_invalid_backend(monkeypatch):
    monkeypatch.setattr(llm_mod, "_LLMS", {})
    current: list[Settings] = []
    monkeypatch.setattr(llm_mod, "get_settings", lambda: current[0])

    current.append(Settings(_env_file=None, llm_backend="dummy"))
    assert isinstance(get_llm(), DummyLLM)

    current[0] = Settings(_env_file=None, llm_backend="ollama")
    assert isinstance(get_llm(), OllamaLLM)

    s_openai = Settings(_env_file=None, llm_backend="openai")
    current[0] = s_openai
    c1 = get_llm()
    assert isinstance(c1, OpenAILLM)
    assert get_llm() is c1

    current[0] = Settings(_env_file=None, llm_backend="openai", openai_model="RedHatAI/Qwen3.5-9B-FP8-dynamic")
    c2 = get_llm()
    assert isinstance(c2, OpenAILLM) and c2 is not c1

    current[0] = Settings(_env_file=None, llm_backend="openai", openai_model="RedHatAI/Qwen3.5-9B-FP8-dynamic",
                          llm_temperature=0.3)
    c3 = get_llm()
    assert isinstance(c3, OpenAILLM) and c3 is not c2

    monkeypatch.setattr(runtime_config, "get_settings", lambda: current[0])
    monkeypatch.setattr(config, "_live", current[0])
    snap = runtime_config.snapshot()
    assert snap["fixed"]["llm_backend"] == "openai"
    assert snap["fixed"]["openai_base_url"] == "http://localhost:8000/v1"

    monkeypatch.setenv("LLM_BACKEND", "invalid-backend")
    with pytest.raises(ValidationError, match="llm_backend"):
        Settings(_env_file=None)
