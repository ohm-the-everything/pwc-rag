"""Closed-loop load test against the running API.

  uv run python loadtest/run_load.py --n 100 --concurrency 4 --tag c4
  uv run python loadtest/run_load.py --n 50 --concurrency 1 --tag c1

Sends a seeded mix of templated questions (lookups, multi-part, fine/deadline,
Omnibus, out-of-scope) to POST /chat, reads the NDJSON stream to the final event, and
records per request: time to first step, end-to-end latency, route, and the agent's own
per-node / per-LLM-call timings. One JSON line per request -> loadtest/results/<tag>.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import time
from datetime import datetime
from pathlib import Path

import httpx

OUT = Path(os.environ.get("LOADTEST_RESULTS", Path(__file__).parent / "results"))

SYSTEMS = [
    "a CV-screening tool for recruiters",
    "a credit-scoring model for consumer loans",
    "an AI proctoring tool that monitors students during exams",
    "an AI triage feature inside a certified medical device",
    "a customer-service chatbot",
    "an emotion-recognition system for call-centre staff",
    "a life-insurance risk pricing model",
    "a remote biometric identification system for shopping malls",
]
TURNOVERS = ["€5m", "€40m", "€250m", "€800m", "€2bn", "€12bn"]
SIZES = ["", " We are an SME.", " We are a small mid-cap company."]

TEMPLATES = {
    "multi_part": [
        "We provide {sys}. Is it high-risk under the AI Act, from when must we comply, and "
        "what is our maximum fine at {to} turnover?{size}",
        "Our company deploys {sys}. What obligations do we have as deployer and what is the "
        "maximum fine for breaching them with {to} turnover?{size}",
    ],
    "lookup": [
        "Is {sys} considered a high-risk AI system?",
        "What transparency obligations apply to {sys}?",
        "Which AI practices are prohibited under the AI Act?",
        "What must deployers of high-risk AI systems do regarding human oversight?",
        "Who must carry out a fundamental rights impact assessment?",
    ],
    "tool": [
        "What is the maximum fine for a company with {to} turnover that uses a prohibited AI practice?{size}",
        "When do the obligations for high-risk AI systems listed in Annex III apply?",
        "By when must a general-purpose AI model placed on the market in 2024 comply?",
    ],
    "omnibus": [
        "What did the Digital Omnibus change about AI literacy?",
        "How did the Digital Omnibus change the deadlines for high-risk AI systems?",
        "Does the SMC fine reduction of the Omnibus apply to prohibited practices?",
    ],
    "out_of_scope": [
        "What is the best pizza in Budapest?",
        "How do I fine-tune a Llama model on my GPU?",
        "Write a haiku about autumn.",
    ],
}
MIX = {"multi_part": 0.3, "lookup": 0.3, "tool": 0.15, "omnibus": 0.15, "out_of_scope": 0.1}


def make_queries(n: int, seed: int) -> list[dict]:
    """Query i depends only on (seed, i), so the first 50 of a 100-query run are exactly
    the 50-query run. Templates repeat by design (realistic for an FAQ-like assistant);
    the number of distinct prompts is reported in the run's meta file."""
    out = []
    for i in range(n):
        rng = random.Random(f"{seed}:{i}")
        cat = rng.choices(list(MIX), weights=list(MIX.values()))[0]
        sys_ = rng.choice(SYSTEMS)
        q = rng.choice(TEMPLATES[cat]).format(sys=sys_, to=rng.choice(TURNOVERS),
                                              size=rng.choice(SIZES))
        out.append({"i": i, "category": cat, "question": q})
    return out


async def one(client: httpx.AsyncClient, url: str, q: dict, today: str, t_start: float) -> dict:
    rec = {**q, "sent_at": time.perf_counter() - t_start}
    t0 = time.perf_counter()
    try:
        async with client.stream("POST", f"{url}/chat",
                                 json={"question": q["question"], "today": today}) as r:
            r.raise_for_status()
            async for line in r.aiter_lines():
                if not line:
                    continue
                ev = json.loads(line)
                if ev["type"] == "step" and "first_step_s" not in rec:
                    rec["first_step_s"] = time.perf_counter() - t0
                elif ev["type"] == "final":
                    rec.update(ok=True, latency_s=time.perf_counter() - t0,
                               server_latency_s=ev["latency_s"], in_scope=ev["in_scope"],
                               action=(ev.get("verdict") or {}).get("action"),
                               rounds=ev.get("round", 0),
                               # every executed subtask, all rounds (plan holds the last round
                               # only); results added by complete_evidence are not subtasks
                               n_subtasks=sum(r.get("tool") != "complete_evidence"
                                              for r in ev.get("results", [])),
                               trace=ev["trace"],
                               rag_retries=sum((r.get("output") or {}).get("retries", 0)
                                               for r in ev.get("results", [])))
                elif ev["type"] == "error":
                    rec.update(ok=False, error=ev["error"], latency_s=time.perf_counter() - t0)
    except Exception as e:
        rec.update(ok=False, error=f"{type(e).__name__}: {e}", latency_s=time.perf_counter() - t0)
    if not rec.setdefault("ok", False):
        rec.setdefault("error", "stream ended without a final event")
        rec.setdefault("latency_s", time.perf_counter() - t0)
    return rec


async def run(url: str, queries: list[dict], concurrency: int, today: str, out_path: Path,
              extra_meta: dict) -> None:
    sem = asyncio.Semaphore(concurrency)
    t_start = time.perf_counter()
    done = 0
    limits = httpx.Limits(max_connections=concurrency + 2)
    async with httpx.AsyncClient(timeout=httpx.Timeout(900.0), limits=limits) as client:
        try:
            health = (await client.get(f"{url}/health")).json()
        except Exception as e:
            health = {"error": str(e)}
        with out_path.open("w") as f:
            async def worker(q):
                nonlocal done
                async with sem:
                    rec = await one(client, url, q, today, t_start)
                rec["finished_at"] = time.perf_counter() - t_start
                f.write(json.dumps(rec, default=str) + "\n")
                f.flush()
                done += 1
                print(f"[{done:3}/{len(queries)}] {rec['category']:12} "
                      f"{'ok ' if rec['ok'] else 'ERR'} {rec['latency_s']:6.1f}s "
                      f"t={rec['finished_at']:7.1f}s" + (f" {rec.get('error')}" if not rec["ok"] else ""),
                      flush=True)
            await asyncio.gather(*(worker(q) for q in queries))
    wall = time.perf_counter() - t_start
    rows = [json.loads(line) for line in out_path.read_text().splitlines() if line]
    n_ok = sum(r["ok"] for r in rows)
    meta = {"concurrency": concurrency, "n": len(queries), "ok": n_ok, "wall_s": wall,
            "attempted_qpm": len(queries) / wall * 60, "throughput_qpm": n_ok / wall * 60,
            "distinct_prompts": len({q["question"] for q in queries}),
            "started_at": datetime.fromtimestamp(time.time() - wall).astimezone()
            .isoformat(timespec="seconds"),
            "server": health, **extra_meta}
    out_path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta))


def provenance() -> dict:
    """Commit, model digest and the API's configuration revision, recorded at run time."""
    import subprocess

    out: dict = {}
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                                text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "src"],
                               capture_output=True, text=True).stdout.strip()
        out["git_commit"] = commit + ("+dirty" if dirty else "")
    except Exception:
        out["git_commit"] = None
    base = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
    model = os.environ.get("OLLAMA_MODEL", "qwen3.5:9b")
    try:
        tags = httpx.get(f"{base}/api/tags", timeout=5).json()["models"]
        out["model_digest"] = next((m["digest"][:12] for m in tags if m["name"] == model), None)
    except Exception:
        out["model_digest"] = None
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--today", default="2026-12-08")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--note", default="", help="free text stored in the meta")
    ap.add_argument("--ollama-slots", type=int, default=None,
                    help="OLLAMA_NUM_PARALLEL of the model server, recorded in the meta")
    a = ap.parse_args()
    if a.concurrency < 1 or a.n < 1:
        ap.error("--concurrency and --n must be positive")
    OUT.mkdir(parents=True, exist_ok=True)
    queries = make_queries(a.n, a.seed)
    asyncio.run(run(a.url, queries, a.concurrency, a.today, OUT / f"{a.tag}.jsonl",
                    {"seed": a.seed, "today": a.today, "mix": MIX, "note": a.note,
                     "ollama_slots": a.ollama_slots, **provenance()}))


if __name__ == "__main__":
    main()
