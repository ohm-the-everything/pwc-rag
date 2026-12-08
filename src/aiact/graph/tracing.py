"""Per-node timing: wraps a node so its wall time and every LLM call made inside it are
appended to state["trace"]. The UI renders this; the load test aggregates it."""

from __future__ import annotations

import functools
import time
from collections.abc import Awaitable, Callable

from aiact.llm import start_recording, stats_to_dicts


def traced(name: str, graph: str = "main"):
    def deco(fn: Callable[..., Awaitable[dict]]):
        @functools.wraps(fn)
        async def wrapper(state, *args, **kwargs):
            calls = start_recording()
            t0 = time.perf_counter()
            update = await fn(state, *args, **kwargs) or {}
            event = {"node": name, "graph": graph, "ms": (time.perf_counter() - t0) * 1000,
                     "llm": stats_to_dicts(calls)}
            if detail := update.pop("_detail", None):
                event["detail"] = detail
            # nested events (e.g. from the RAG subgraph) come first, then this node's own
            update["trace"] = [*update.get("trace", []), event]
            return update
        return wrapper
    return deco
