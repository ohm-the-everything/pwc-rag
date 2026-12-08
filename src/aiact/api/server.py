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

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from aiact.config import get_settings
from aiact.graph.main_graph import graph
from aiact.llm import get_llm
from aiact.retrieval.store import get_store


class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    today: str | None = Field(None, description="ISO date to treat as today (evaluation)")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # load ONNX models and the LLM once, so the first user does not pay for it
    await asyncio.to_thread(get_store().warmup)
    if get_settings().llm_backend != "dummy":
        try:
            await get_llm().text("Reply with OK.", "ping")
        except Exception as e:  # the API still starts; /health reports the problem
            print(f"LLM warm-up failed: {e}")
    yield


app = FastAPI(title="EU AI Act agent", lifespan=lifespan)


@app.get("/health")
async def health() -> dict:
    s = get_settings()
    try:
        n = get_store().client.count(s.collection).count
        store = f"ok ({n} chunks)"
    except Exception as e:
        store = f"error: {e}"
    return {"status": "ok", "llm": get_llm().name, "store": store,
            "grade_mode": s.grade_mode}


def _final(state: dict, t0: float) -> dict:
    return {"type": "final", "answer": state.get("answer", ""),
            "citations": state.get("citations", []), "verdict": state.get("verdict", {}),
            "in_scope": state.get("in_scope"), "plan": state.get("plan", []),
            "plan_rationale": state.get("plan_rationale", ""),
            "results": state.get("results", []), "trace": state.get("trace", []),
            "round": state.get("round", 0), "latency_s": time.perf_counter() - t0}


async def run_stream(req: ChatRequest):
    t0 = time.perf_counter()
    inputs = {"question": req.question, **({"today": req.today} if req.today else {})}
    final: dict = {}
    try:
        async for ns, mode, chunk in graph.astream(inputs, stream_mode=["updates", "values"],
                                                   subgraphs=True):
            if mode == "values" and not ns:
                final = chunk
            elif mode == "updates":
                for node, update in chunk.items():
                    for ev in (update or {}).get("trace", []):
                        if ev["node"] == node:  # the node's own event, not nested ones
                            yield json.dumps({"type": "step", "t": time.perf_counter() - t0,
                                              **ev}, default=str) + "\n"
        yield json.dumps(_final(final, t0), default=str) + "\n"
    except Exception as e:
        yield json.dumps({"type": "error", "error": f"{type(e).__name__}: {e}",
                          "latency_s": time.perf_counter() - t0}) + "\n"


@app.post("/chat")
async def chat(req: ChatRequest):
    return StreamingResponse(run_stream(req), media_type="application/x-ndjson")
