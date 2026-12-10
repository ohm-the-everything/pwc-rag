"""LLM access behind one small interface, with three backends:

* OllamaLLM - a local open-weight model (default qwen3.5:9b) through langchain-ollama.
  Structured calls use Ollama's JSON-schema constrained decoding.
* OpenAILLM - an OpenAI-compatible HTTP server (vLLM / SGLang) over httpx.AsyncClient,
  using response_format json_schema for structured calls.
* DummyLLM  - deterministic, rule-based stand-in so the stack, tests and CI run
  without a model (allowed by the assignment).

Every call records timing and token counts into a per-node context variable, which the
graph's tracing wrapper attaches to the state. This is what the load-test bottleneck
analysis is built on.
"""

from __future__ import annotations

import contextvars
import logging
import time
from dataclasses import asdict, dataclass
from typing import TypeVar

import httpx
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError

from aiact.config import Settings, get_settings

T = TypeVar("T", bound=BaseModel)


@dataclass
class CallStats:
    kind: str  # structured | text
    schema: str
    latency_s: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    prompt_eval_s: float = 0.0  # prefill
    eval_s: float = 0.0  # decode
    load_s: float = 0.0
    # latency not explained by Ollama's own timings: queueing + HTTP + parsing
    overhead_s: float = 0.0
    started_at: float = 0.0  # wall clock (time.time()) at request start, for interval unions
    valid: bool = True  # False: the structured output failed schema validation
    stop_reason: str = ""  # Ollama's done_reason: "stop", or "length" when the cap cut it


_calls: contextvars.ContextVar[list[CallStats] | None] = contextvars.ContextVar(
    "llm_calls", default=None)


def start_recording() -> list[CallStats]:
    calls: list[CallStats] = []
    _calls.set(calls)
    return calls


def _record(stats: CallStats) -> None:
    s = get_settings()
    cap = {"Draft": s.max_tokens_claims, "text": s.max_tokens_text}.get(stats.schema, s.max_tokens_structured)
    if stats.prompt_tokens + cap >= .9 * s.llm_num_ctx:
        logging.getLogger(__name__).warning(
            "LLM prompt_tokens=%s plus output cap=%s approaches context num_ctx=%s",
            stats.prompt_tokens, cap, s.llm_num_ctx)
    calls = _calls.get()
    if calls is not None:
        calls.append(stats)


def had_truncated_call(schema: type[BaseModel]) -> bool:
    return any(call.schema == schema.__name__ and call.stop_reason == "length"
               for call in _calls.get() or ())


_RAISE = object()


def _structured_cap(schema: type[BaseModel], s: Settings) -> int:
    from aiact.graph.state import Draft

    return s.max_tokens_claims if schema is Draft else s.max_tokens_structured


class LLM:
    name = "base"

    async def structured(self, system: str, user: str, schema: type[T], ctx: dict | None = None,
                         fallback=_RAISE) -> T | None:
        """JSON-schema output; one retry on malformed JSON, then `fallback` (which may be
        None) if one is given, else the validation error is raised."""
        for _ in (1, 2):
            try:
                return await self._structured(system, user, schema, ctx)
            except ValidationError as e:
                err = e
                calls = _calls.get()
                if calls and calls[-1].schema == schema.__name__:
                    calls[-1].valid = False  # the call happened; its output was unusable
        if fallback is not _RAISE:
            return fallback
        raise err

    async def _structured(self, system: str, user: str, schema: type[T], ctx: dict | None) -> T:
        raise NotImplementedError

    async def text(self, system: str, user: str, ctx: dict | None = None) -> str:
        raise NotImplementedError


# --------------------------------------------------------------------------- Ollama


class OllamaLLM(LLM):
    def __init__(self, s: Settings):
        from langchain_ollama import ChatOllama

        self.name = f"ollama:{s.ollama_model}"
        common = dict(model=s.ollama_model, base_url=s.ollama_base_url,
                      temperature=s.llm_temperature, num_ctx=s.llm_num_ctx, reasoning=False,
                      keep_alive="30m", client_kwargs={"timeout": s.llm_timeout_s})
        self._chat = ChatOllama(**common, num_predict=s.max_tokens_text)
        self._factory = lambda fmt, cap: ChatOllama(**common, format=fmt, num_predict=cap)
        self._s = s
        self._max_tokens_structured = s.max_tokens_structured
        self._max_tokens_claims = s.max_tokens_claims
        self._schema_models: dict[type, object] = {}

    @staticmethod
    def _stats(kind: str, schema: str, msg, latency: float, started_at: float) -> CallStats:
        md = getattr(msg, "response_metadata", {}) or {}
        ns = 1e-9
        st = CallStats(
            kind=kind, schema=schema, latency_s=latency,
            prompt_tokens=md.get("prompt_eval_count", 0) or 0,
            completion_tokens=md.get("eval_count", 0) or 0,
            prompt_eval_s=(md.get("prompt_eval_duration", 0) or 0) * ns,
            eval_s=(md.get("eval_duration", 0) or 0) * ns,
            load_s=(md.get("load_duration", 0) or 0) * ns,
            started_at=started_at,
            stop_reason=md.get("done_reason", "") or "",
        )
        st.overhead_s = max(latency - st.prompt_eval_s - st.eval_s - st.load_s, 0.0)
        return st

    async def _structured(self, system, user, schema, ctx):
        model = self._schema_models.get(schema)
        if model is None:
            model = self._schema_models[schema] = self._factory(
                schema.model_json_schema(), _structured_cap(schema, self._s)
            )
        wall, t0 = time.time(), time.perf_counter()
        msg = await model.ainvoke([SystemMessage(system), HumanMessage(user)])
        _record(self._stats("structured", schema.__name__, msg, time.perf_counter() - t0, wall))
        return schema.model_validate_json(msg.content)

    async def text(self, system, user, ctx=None):
        wall, t0 = time.time(), time.perf_counter()
        msg = await self._chat.ainvoke([SystemMessage(system), HumanMessage(user)])
        st = self._stats("text", "text", msg, time.perf_counter() - t0, wall)
        _record(st)
        text = msg.content.strip()
        if st.stop_reason == "length":
            text = cut_to_last_sentence(text) + TRUNCATED_NOTE
        return text


TRUNCATED_NOTE = ("\n\n> ℹ️ The answer reached its length limit and was shortened to the "
                  "last complete sentence. Ask about one part at a time for more detail.")


def cut_to_last_sentence(text: str) -> str:
    """Drop the unfinished tail of a cut-off answer: keep up to the last line break or
    sentence end, whichever is later."""
    cut = max(text.rfind("\n"), *(text.rfind(p) for p in (". ", ".\n", "! ", "? ")))
    return text[: cut + 1].rstrip() if cut > len(text) // 2 else text


# --------------------------------------------------------------------------- OpenAI (vLLM)


class OpenAILLM(LLM):
    """OpenAI-compatible /v1/chat/completions client over httpx (targets vLLM / SGLang)."""

    def __init__(self, s: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.name = f"openai:{s.openai_model}"
        self._s = s
        self._base_url = s.openai_base_url.rstrip("/")
        client_kwargs: dict = {
            "timeout": httpx.Timeout(s.llm_timeout_s, connect=30.0),
            "limits": httpx.Limits(max_connections=128, max_keepalive_connections=64),
        }
        if transport is not None:
            client_kwargs["transport"] = transport
        self._client = httpx.AsyncClient(**client_kwargs)

    def _headers(self) -> dict[str, str]:
        # Explicit User-Agent required by RunPod's Cloudflare proxy (rejects python-httpx).
        headers = {"User-Agent": "eval-client/1.0"}
        if self._s.openai_api_key and self._s.openai_api_key.get_secret_value():
            headers["Authorization"] = f"Bearer {self._s.openai_api_key.get_secret_value()}"
        return headers

    def _payload(
        self,
        system: str,
        user: str,
        max_tokens: int,
        schema: type[BaseModel] | None = None,
    ) -> dict:
        body: dict = {
            "model": self._s.openai_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self._s.llm_temperature,
            "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": self._s.openai_enable_thinking},
        }
        if self._s.llm_temperature == 0.0:
            body["seed"] = 0
        if schema is not None:
            # Omit strict: true so Pydantic optional defaults and discriminated unions
            # pass vLLM/SGLang grammar compilers cleanly.
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "schema": schema.model_json_schema(),
                },
            }
        return body

    async def _post(self, payload: dict) -> dict:
        r = await self._client.post(
            f"{self._base_url}/chat/completions",
            headers=self._headers(),
            json=payload,
        )
        r.raise_for_status()
        return r.json()

    @staticmethod
    def _stats(kind: str, schema: str, data: dict, latency: float, started_at: float) -> CallStats:
        usage = data.get("usage") or {}
        choices = data.get("choices") or [{}]
        stop_reason = (choices[0].get("finish_reason") if choices else None) or ""
        return CallStats(
            kind=kind,
            schema=schema,
            latency_s=latency,
            prompt_tokens=usage.get("prompt_tokens", 0) or 0,
            completion_tokens=usage.get("completion_tokens", 0) or 0,
            started_at=started_at,
            stop_reason=stop_reason,
        )

    async def _structured(self, system: str, user: str, schema: type[T], ctx: dict | None) -> T:
        payload = self._payload(system, user, _structured_cap(schema, self._s), schema)
        wall, t0 = time.time(), time.perf_counter()
        data = await self._post(payload)
        _record(self._stats("structured", schema.__name__, data, time.perf_counter() - t0, wall))
        content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        return schema.model_validate_json(content)

    async def text(self, system: str, user: str, ctx: dict | None = None) -> str:
        payload = self._payload(system, user, self._s.max_tokens_text)
        wall, t0 = time.time(), time.perf_counter()
        data = await self._post(payload)
        st = self._stats("text", "text", data, time.perf_counter() - t0, wall)
        _record(st)
        content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
        if st.stop_reason == "length":
            content = cut_to_last_sentence(content) + TRUNCATED_NOTE
        return content


# --------------------------------------------------------------------------- Dummy


class DummyLLM(LLM):
    """Keyword rules standing in for each structured decision. Good enough to exercise
    every graph path deterministically; not meant to be smart."""

    name = "dummy"

    async def _structured(self, system, user, schema, ctx):
        from aiact.graph import dummy_rules  # local import: avoid a cycle

        t0 = time.perf_counter()
        out = dummy_rules.respond(schema, ctx or {}, user)
        _record(CallStats("structured", schema.__name__, time.perf_counter() - t0))
        return out

    async def text(self, system, user, ctx=None):
        from aiact.graph import dummy_rules

        t0 = time.perf_counter()
        out = dummy_rules.compose_answer(ctx or {})
        _record(CallStats("text", "text", time.perf_counter() - t0))
        return out


_LLMS: dict[tuple, LLM] = {}


def get_llm() -> LLM:
    """The LLM client for the current settings. Clients bind temperature and output caps,
    so there is one per distinct combination (runtime configuration can change them)."""
    s = get_settings()
    key = (
        s.llm_backend,
        s.ollama_base_url,
        s.ollama_model,
        s.openai_base_url,
        s.openai_model,
        s.openai_api_key,
        s.openai_enable_thinking,
        s.llm_temperature,
        s.llm_num_ctx,
        s.llm_timeout_s,
        s.max_tokens_text,
        s.max_tokens_structured,
        s.max_tokens_claims,
    )
    if key not in _LLMS:
        if s.llm_backend == "dummy":
            _LLMS[key] = DummyLLM()
        elif s.llm_backend == "openai":
            _LLMS[key] = OpenAILLM(s)
        elif s.llm_backend == "ollama":
            _LLMS[key] = OllamaLLM(s)
        else:
            raise ValueError(f"Unknown llm_backend: {s.llm_backend!r}")
    return _LLMS[key]


def stats_to_dicts(calls: list[CallStats]) -> list[dict]:
    return [asdict(c) for c in calls]
