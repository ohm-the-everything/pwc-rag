"""FastAPI service. POST /chat streams the agent's progress as NDJSON:

  {"type": "step", "graph": "main"|"rag", "node": ..., "ms": ..., "llm": [...], "detail": {...}}
  ...
  {"type": "final", "answer": ..., "citations": [...], "verdict": {...}, "plan": [...],
   "results": [...], "trace": [...], "latency_s": ...}
"""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from aiact import runtime_config
from aiact.config import ROOT, base_settings, get_settings
from aiact.graph.main_graph import graph
from aiact.llm import get_llm
from aiact.retrieval.store import get_store


class ConfigUpdate(BaseModel):
    settings: dict = Field(default_factory=dict, description="setting name -> new value")
    prompts: dict[str, str] = Field(default_factory=dict, description="prompt name -> new text")


class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    today: date | None = Field(None, description="ISO date to treat as today (evaluation)")
    grounded: bool | None = Field(
        None, description="Grounded-facts mode: every statement carries a verbatim quote that "
                          "code finds in its source. Omit to use the server setting (QUOTE_CLAIMS).")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # load ONNX models and the LLM once, so the first user does not pay for it. A missing
    # or unreadable index must not stop the API: /health then reports 503.
    try:
        await asyncio.to_thread(get_store().warmup)
    except Exception as e:
        print(f"store warm-up failed: {type(e).__name__}: {e}")
    app.state.llm_status = "ok"
    if get_settings().llm_backend != "dummy":
        try:
            await get_llm().text("Reply with OK.", "ping")
        except Exception as e:  # the API still starts; /health reports the problem
            app.state.llm_status = f"warm-up failed: {type(e).__name__}: {e}"
            print(f"LLM {app.state.llm_status}")
    yield


app = FastAPI(title="EU AI Act agent", lifespan=lifespan)


@app.get("/config")
async def get_config() -> dict:
    """Current prompts and tunable settings, with their defaults and descriptions."""
    return {"editable": base_settings().allow_runtime_config, **runtime_config.snapshot()}


def _check_editable(authorization: str | None) -> None:
    if not base_settings().allow_runtime_config:
        raise HTTPException(403, "runtime configuration is disabled (ALLOW_RUNTIME_CONFIG=false)")

    token = base_settings().runtime_config_token
    if token and not secrets.compare_digest(
            (authorization or "").encode(), f"Bearer {token.get_secret_value()}".encode()):
        raise HTTPException(401, "valid configuration bearer token required")


@app.put("/config")
async def put_config(update: ConfigUpdate, authorization: str | None = Header(default=None)) -> dict:
    """Change prompts and settings for all following requests (in memory, process-wide)."""
    _check_editable(authorization)
    try:
        changed = runtime_config.apply(update.settings, update.prompts)
    except runtime_config.ConfigError as e:
        raise HTTPException(422, str(e)) from e
    return {"changed": changed, **runtime_config.snapshot()}


@app.post("/config/reset")
async def reset_config(authorization: str | None = Header(default=None)) -> dict:
    _check_editable(authorization)
    runtime_config.reset()
    return runtime_config.snapshot()


@app.get("/health")
async def health():
    """200 when the index is readable; 503 otherwise (Compose waits on this). An LLM that
    failed its warm-up is reported but does not fail the check: it may come up later."""
    s = get_settings()
    try:
        n = await asyncio.to_thread(get_store().count)
        store, ok = f"ok ({n} chunks)", n > 0
    except Exception as e:
        store, ok = f"error: {e}", False
    body = {"status": "ok" if ok else "unavailable", "llm": get_llm().name,
            "llm_status": getattr(app.state, "llm_status", "unknown"), "store": store,
            "grade_mode": s.grade_mode}
    return JSONResponse(body, status_code=200 if ok else 503)


def _answer_mode(trace: list[dict]) -> str | None:
    """The mode the last synthesizer pass actually used: "claims", or "free_text" (also
    when claims were asked for and the writer fell back). None if nothing was written."""
    for ev in reversed(trace):
        if ev.get("node") == "synthesizer":
            return "claims" if (ev.get("detail") or {}).get("mode") == "claims" else "free_text"
    return None


def _final(state: dict, t0: float, rev: runtime_config.Revision) -> dict:
    return {"type": "final", "answer": state.get("answer", ""),
            "config_revision": rev.id, "config_changes": list(rev.changes),
            "citations": state.get("citations", []), "verdict": state.get("verdict", {}),
            "claims": state.get("claims", []),
            "in_scope": state.get("in_scope"), "today": state.get("today"),
            # the mode asked for (request or setting), and the mode the answer really used
            "grounded": state.get("grounded", get_settings().quote_claims),
            "answer_mode": _answer_mode(state.get("trace", [])),
            "plan": state.get("plan", []),
            "results": state.get("results", []), "trace": state.get("trace", []),
            "round": state.get("round", 0), "latency_s": time.perf_counter() - t0}


async def run_stream(req: ChatRequest):
    t0 = time.perf_counter()
    inputs = {"question": req.question, **({"today": req.today.isoformat()} if req.today else {}),
              **({"grounded": req.grounded} if req.grounded is not None else {})}
    final: dict = {}
    # one configuration revision for the whole request, across all nodes and branches
    rev = runtime_config.bind_live()
    try:
        async for ns, mode, chunk in graph.astream(inputs, stream_mode=["updates", "values"],
                                                   subgraphs=True):
            if mode == "values" and not ns:
                final = chunk
            elif mode == "updates":
                # ns identifies the branch: ('run_subtask:<task id>',) for a RAG step
                branch = ns[0].split(":", 1)[-1][:8] if ns else None
                for node, update in chunk.items():
                    for ev in (update or {}).get("trace", []):
                        if ev["node"] == node:  # the node's own event, not nested ones
                            yield json.dumps({"type": "step", "t": time.perf_counter() - t0,
                                              "branch": branch, **ev}, default=str) + "\n"
        yield json.dumps(_final(final, t0, rev), default=str) + "\n"
    except Exception as e:
        yield json.dumps({"type": "error", "error": f"{type(e).__name__}: {e}",
                          "latency_s": time.perf_counter() - t0}) + "\n"


@app.post("/chat")
async def chat(req: ChatRequest):
    return StreamingResponse(run_stream(req), media_type="application/x-ndjson")


# The HTML documentation (docs/site, built by docs/build_site.py), at /guide/.
SITE = ROOT / "docs" / "site"
if SITE.is_dir():
    app.mount("/guide", StaticFiles(directory=SITE, html=True), name="guide")

    @app.get("/", include_in_schema=False)
    async def root() -> RedirectResponse:
        return RedirectResponse("/guide/")
