"""The claude-cli reference backend: schema clean-up and output parsing (no CLI call)."""

import asyncio

from aiact.config import Settings
from aiact.graph.state import Plan
from aiact.llm import ClaudeCliLLM, _strict_schema


def test_strict_schema_drops_discriminator_everywhere():
    schema = _strict_schema(Plan.model_json_schema())
    assert "discriminator" not in repr(schema)
    assert schema["properties"].keys() == Plan.model_json_schema()["properties"].keys()


def test_structured_and_text_parse_cli_json(monkeypatch):
    llm = ClaudeCliLLM(Settings(llm_backend="claude-cli"))
    replies = iter([
        {"structured_output": {"subtasks": [{"kind": "search", "query": "Annex III"}]},
         "usage": {"input_tokens": 3, "cache_read_input_tokens": 10, "output_tokens": 5},
         "stop_reason": "tool_use"},
        {"result": " An answer. ", "usage": {}, "stop_reason": "end_turn"},
    ])

    async def fake_run(system, user, schema):
        return next(replies)

    monkeypatch.setattr(llm, "_run", fake_run)
    plan = asyncio.run(llm._structured("sys", "user", Plan, None))
    assert plan.subtasks[0].kind == "search"
    assert asyncio.run(llm.text("sys", "user")) == "An answer."
