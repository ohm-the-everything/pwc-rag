"""FastAPI service. POST /chat streams the agent's progress as NDJSON:

  {"type": "step", "graph": "main"|"rag", "node": ..., "ms": ..., "llm": [...], "detail": {...}}
  ...
  {"type": "final", "answer": ..., "citations": [...], "verdict": {...}, "plan": [...],
   "results": [...], "trace": [...], "latency_s": ...}
"""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from aiact.config import get_settings
from aiact.graph.main_graph import graph
from aiact.llm import get_llm
from aiact.retrieval.store import get_store


class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    today: date | None = Field(None, description="ISO date to treat as today (evaluation)")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # load ONNX models and the LLM once, so the first user does not pay for it
    await asyncio.to_thread(get_store().warmup)
    app.state.llm_status = "ok"
    if get_settings().llm_backend != "dummy":
        try:
            await get_llm().text("Reply with OK.", "ping")
        except Exception as e:  # the API still starts; /health reports the problem
            app.state.llm_status = f"warm-up failed: {type(e).__name__}: {e}"
            print(f"LLM {app.state.llm_status}")
    yield


app = FastAPI(title="EU AI Act agent", lifespan=lifespan)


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


def _final(state: dict, t0: float) -> dict:
    return {"type": "final", "answer": state.get("answer", ""),
            "citations": state.get("citations", []), "verdict": state.get("verdict", {}),
            "in_scope": state.get("in_scope"), "plan": state.get("plan", []),
            "results": state.get("results", []), "trace": state.get("trace", []),
            "round": state.get("round", 0), "latency_s": time.perf_counter() - t0}


async def run_stream(req: ChatRequest):
    t0 = time.perf_counter()
    inputs = {"question": req.question, **({"today": req.today.isoformat()} if req.today else {})}
    final: dict = {}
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
        yield json.dumps(_final(final, t0), default=str) + "\n"
    except Exception as e:
        yield json.dumps({"type": "error", "error": f"{type(e).__name__}: {e}",
                          "latency_s": time.perf_counter() - t0}) + "\n"


@app.post("/chat")
async def chat(req: ChatRequest):
    return StreamingResponse(run_stream(req), media_type="application/x-ndjson")
