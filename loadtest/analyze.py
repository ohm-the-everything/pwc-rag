"""Summarise load-test runs: latency percentiles, throughput, and where the time goes.

  uv run python loadtest/analyze.py c1 c4 c4-llmgrade

Writes loadtest/results/report.md and PNG charts next to it (LOADTEST_RESULTS=<dir>
reads and writes another results directory).
"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

RES = Path(os.environ.get("LOADTEST_RESULTS", Path(__file__).parent / "results"))


def n_subtasks(r: dict) -> int:
    """Planned subtasks a request executed, all rounds, counted from its trace. The
    `n_subtasks` field saved by older runs also counted the result complete_evidence adds."""
    if r.get("trace"):
        return sum(e["node"] == "run_subtask" and e["graph"] == "main" for e in r["trace"])
    return r["n_subtasks"]


def load(tag: str) -> tuple[list[dict], dict]:
    rows = [json.loads(line) for line in (RES / f"{tag}.jsonl").read_text().splitlines() if line]
    meta = json.loads((RES / f"{tag}.meta.json").read_text())
    return rows, meta


def pct(xs, p):
    return float(np.percentile(xs, p)) if xs else float("nan")


def busy_time(intervals: list[tuple[float, float]]) -> float:
    """Length of the union of [start, end) intervals: wall time with >= 1 call in flight."""
    total, cur_s, cur_e = 0.0, None, None
    for s_, e_ in sorted(intervals):
        if cur_e is None or s_ > cur_e:
            if cur_e is not None:
                total += cur_e - cur_s
            cur_s, cur_e = s_, e_
        else:
            cur_e = max(cur_e, e_)
    return total + ((cur_e - cur_s) if cur_e is not None else 0.0)


def llm_wall_s(r: dict) -> float:
    """Wall-clock seconds this request spent waiting for >= 1 LLM call. Parallel subtasks
    overlap, so summing call latencies would double-count."""
    calls = [c for e in r["trace"] for c in e.get("llm", [])]
    if calls and all(c.get("started_at") for c in calls):
        return busy_time([(c["started_at"], c["started_at"] + c["latency_s"]) for c in calls])
    return sum(c["latency_s"] for c in calls)  # older runs without start times


def analyse(tag: str) -> dict:
    rows, meta = load(tag)
    ok = [r for r in rows if r["ok"]]
    if not ok:
        return {"tag": tag, **meta, "ok": 0, "errors": len(rows), "_lat": []}
    lat = [r["latency_s"] for r in ok]
    full = [r for r in ok if r.get("in_scope")]

    # time per node (sum over requests); RAG nodes are nested inside run_subtask
    node_s: dict[str, float] = defaultdict(float)
    llm = defaultdict(lambda: defaultdict(float))  # schema -> metric -> sum
    for r in ok:
        for e in r["trace"]:
            node_s[f"{e['graph']}:{e['node']}"] += e["ms"] / 1000
            for c in e.get("llm", []):
                d = llm[c["schema"]]
                d["calls"] += 1
                for k in ("latency_s", "prompt_eval_s", "eval_s", "load_s", "overhead_s",
                          "prompt_tokens", "completion_tokens"):
                    d[k] += c.get(k, 0) or 0
    llm_total = sum(d["latency_s"] for d in llm.values())  # call-seconds (work), may overlap
    prefill = sum(d["prompt_eval_s"] for d in llm.values())
    decode = sum(d["eval_s"] for d in llm.values())
    overhead = sum(d["overhead_s"] for d in llm.values())
    # wall time per request with an LLM call in flight (union of intervals), and the rest:
    # retrieval, rerank, tools, graph glue
    req_llm = [llm_wall_s(r) for r in ok]
    non_llm = [max(r["server_latency_s"] - x, 0.0) for r, x in zip(ok, req_llm, strict=True)]
    return {
        "tag": tag, **meta, "ok": len(ok), "errors": len(rows) - len(ok),
        "p50": pct(lat, 50), "p90": pct(lat, 90), "p95": pct(lat, 95), "p99": pct(lat, 99),
        "mean": float(np.mean(lat)), "max": max(lat),
        "first_step_p50": pct([r["first_step_s"] for r in ok if "first_step_s" in r], 50),
        "full_p50": pct([r["latency_s"] for r in full], 50),
        "refused_p50": pct([r["latency_s"] for r in ok if r.get("in_scope") is False], 50),
        "llm_calls_per_req": sum(d["calls"] for d in llm.values()) / len(ok),
        # share of request wall time with an LLM call in flight (overlap counted once)
        "llm_share_of_server_time": sum(req_llm) / max(sum(r["server_latency_s"] for r in ok), 1e-9),
        "llm_call_s_per_req": llm_total / len(ok),
        "prefill_s": prefill, "decode_s": decode, "llm_overhead_s": overhead,
        "llm_total_s": llm_total, "non_llm_p50_s": pct(non_llm, 50),
        "decode_tok_per_s": sum(d["completion_tokens"] for d in llm.values()) / max(decode, 1e-9),
        "prefill_tok_per_s": sum(d["prompt_tokens"] for d in llm.values()) / max(prefill, 1e-9),
        "node_s": dict(sorted(node_s.items(), key=lambda kv: -kv[1])),
        "llm_by_schema": {k: dict(v) for k, v in llm.items()},
        "by_category": {c: pct([r["latency_s"] for r in ok if r["category"] == c], 50)
                        for c in sorted({r["category"] for r in ok})},
        "by_subtasks": {n: pct([r["latency_s"] for r in full if n_subtasks(r) == n], 50)
                        for n in sorted({n_subtasks(r) for r in full})},
        "rag_retry_rate": float(np.mean([r["rag_retries"] > 0 for r in full])) if full else 0,
        "revision_rate": float(np.mean([r["rounds"] > 0 for r in full])) if full else 0,
        "_lat": lat,
    }


def charts(results: list[dict]) -> None:
    # 1) latency CDF per run
    results = [r for r in results if r["ok"]]
    if not results:
        return
    fig, ax = plt.subplots(figsize=(7, 4))
    for r in results:
        xs = np.sort(r["_lat"])
        ax.step(xs, np.arange(1, len(xs) + 1) / len(xs), where="post", label=f"{r['tag']} (c={r['concurrency']})")
    ax.set_xlabel("end-to-end latency (s)")
    ax.set_ylabel("fraction of requests")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(RES / "latency_cdf.png", dpi=120)
    plt.close(fig)

    # 2) where LLM time goes, per run: prefill / decode / queue+overhead / load
    fig, ax = plt.subplots(figsize=(7, 3.5))
    labels = [r["tag"] for r in results]
    parts = [("decode", "decode_s"), ("prefill", "prefill_s"), ("queue + HTTP", "llm_overhead_s")]
    left = np.zeros(len(results))
    for name, key in parts:
        vals = np.array([r[key] / r["ok"] for r in results])
        ax.barh(labels, vals, left=left, label=name)
        left += vals
    ax.set_xlabel("LLM seconds per request (summed over calls)")
    ax.legend(loc="lower right")
    fig.tight_layout()
    fig.savefig(RES / "llm_breakdown.png", dpi=120)
    plt.close(fig)

    # 3) time by node for the first run
    r = results[0]
    items = [(k, v / r["ok"]) for k, v in r["node_s"].items() if k != "main:run_subtask"][:12]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.barh([k for k, _ in items][::-1], [v for _, v in items][::-1])
    ax.set_xlabel(f"seconds per request ({r['tag']})")
    fig.tight_layout()
    fig.savefig(RES / "node_time.png", dpi=120)
    plt.close(fig)


def report(results: list[dict]) -> str:
    lines = ["# Load test results", "",
             "| run | conc. | n | errors | p50 s | p90 s | p95 s | p99 s | max s | first step p50 s | throughput q/min (ok) | LLM calls/req |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    bad = [r for r in results if not r["ok"]]
    results = [r for r in results if r["ok"]]
    lines += [f"| {r['tag']} | {r['concurrency']} | {r['n']} | {r['errors']} | all failed |||||||| " for r in bad]
    for r in results:
        lines.append(f"| {r['tag']} | {r['concurrency']} | {r['n']} | {r['errors']} | {r['p50']:.1f} | "
                     f"{r['p90']:.1f} | {r['p95']:.1f} | {r['p99']:.1f} | {r['max']:.1f} | "
                     f"{r['first_step_p50']:.1f} | {r['throughput_qpm']:.2f} | {r['llm_calls_per_req']:.1f} |")
    lines += ["", "LLM wall share = share of request time with >= 1 LLM call in flight (parallel "
              "calls counted once). The per-request seconds below are summed call-seconds (work).",
              "", "| run | LLM wall share | LLM call-s/req | decode s/req | prefill s/req | queue+HTTP s/req | non-LLM p50 s | decode tok/s | prefill tok/s | RAG retry rate | revision rate |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        n = r["ok"]
        lines.append(f"| {r['tag']} | {r['llm_share_of_server_time']:.1%} | {r['llm_call_s_per_req']:.1f} | {r['decode_s'] / n:.1f} | "
                     f"{r['prefill_s'] / n:.1f} | {r['llm_overhead_s'] / n:.1f} | {r['non_llm_p50_s']:.2f} | "
                     f"{r['decode_tok_per_s']:.0f} | {r['prefill_tok_per_s']:.0f} | "
                     f"{r['rag_retry_rate']:.0%} | {r['revision_rate']:.0%} |")
    for r in results:
        lines += ["", f"## {r['tag']}: LLM calls by step", "",
                  "| step (schema) | calls | mean latency s | mean prompt tok | mean output tok | decode share |",
                  "|---|---|---|---|---|---|"]
        for k, d in sorted(r["llm_by_schema"].items(), key=lambda kv: -kv[1]["latency_s"]):
            c = d["calls"]
            lines.append(f"| {k} | {c:.0f} | {d['latency_s'] / c:.2f} | {d['prompt_tokens'] / c:.0f} | "
                         f"{d['completion_tokens'] / c:.0f} | {d['eval_s'] / max(d['latency_s'], 1e-9):.0%} |")
        lines += ["", "p50 latency by category: " + ", ".join(
            f"{k} {v:.1f}s" for k, v in r["by_category"].items()),
            "p50 latency by number of subtasks: " + ", ".join(
            f"{k}: {v:.1f}s" for k, v in r["by_subtasks"].items())]
    return "\n".join(lines) + "\n"


def main() -> None:
    tags = sys.argv[1:]
    results = [analyse(t) for t in tags]
    charts(results)
    md = report(results)
    (RES / "report.md").write_text(md)
    print(md)
    slim = [{k: v for k, v in r.items() if not k.startswith("_")} for r in results]
    (RES / "summary.json").write_text(json.dumps(slim, indent=2))


if __name__ == "__main__":
    main()
