"""Plan-level evidence replay: what the writer is shown for whole plans, with and without
deterministic evidence completion (aiact.graph.completion), under several rerank floors.

  uv run python eval/plan_replay.py [--tag x]

Dev questions: every distinct first-round plan the planner wrote in the saved agent runs
(eval/results/agent-*.json), weighted by how often it was written, run through the real
run_subtask (validate_plan, tools, the RAG subgraph) with RAG retries off, so no LLM is
called. Held-out questions have no saved plans: one search with the raw question plus the
tool calls their rubric expects (an approximation, reported separately).

Metric per question (plans weighted), then averaged over questions, on the gold of
eval/retrieval_eval.py:
  writer    gold among the passages the writer is shown (the whole plan shares the
            context budget)
  passages / kchars   size of that evidence
  added     share of plans where completion added a result
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import retrieval_eval as rev
import yaml

from aiact import config
from aiact.config import get_settings
from aiact.evidence import select_evidence
from aiact.graph import completion, main_graph, rag_subgraph
from aiact.graph.state import Subtask
from aiact.ingest.parse import load_corpus

HERE = Path(__file__).parent
FLOORS = {"floor 1.0": 1.0, "floor -2": -2.0, "floor -10": -10.0}


def saved_plans(results: Path = rev.OUT, run_list: Path | None = None) -> dict[str, Counter]:
    """First-round planner subtasks per question id, as JSON keys, over saved runs."""
    out: dict[str, Counter] = defaultdict(Counter)
    for path in rev.run_files(results, run_list):
        try:
            rows = json.loads(path.read_text()).get("rows", [])
        except (json.JSONDecodeError, AttributeError):
            continue
        for row in rows:
            for ev in row.get("trace") or []:
                d = ev.get("detail")
                if ev.get("node") == "planner" and isinstance(d, dict) and not d.get("replan"):
                    subtasks = d.get("subtasks") or []
                    if subtasks:
                        out[row["id"]][json.dumps(subtasks, sort_keys=True)] += 1
                    break
    return out


def rubric_plan(q: dict) -> list[dict]:
    plan = [{"kind": "search", "query": q["question"]}]
    for t in q.get("tools") or []:
        args = {k: v for k, v in t.items() if k != "tool"}
        kind = "fine" if t["tool"] == "fine_calculator" else "deadline"
        plan.append({"kind": kind, "query": kind, **args})
    return plan


def shown(results: list[dict]) -> list[tuple[str, int]]:
    return [(pid, len(block)) for _, _, group in select_evidence(results)
            for pid, *_, block in group if pid]


async def run_plan(question: str, plan: list[dict], today: str, validate: bool) -> list[dict]:
    """Saved plans are already validated (validate_plan is not idempotent: a fine-tier
    step would gain another search); rubric plans are validated like planner output."""
    subtasks = [Subtask(**st) for st in plan]
    if validate:
        subtasks = main_graph.validate_plan(subtasks, question, get_settings().max_subtasks)
    results = []
    for i, st in enumerate(subtasks):
        out = await main_graph.run_subtask(
            {"question": question, "today": today, "round": 0, "id": i,
             "subtask": st.model_dump()}, {})
        results += out["results"]
    return results


def score(gold, results, store, question) -> dict:
    base = shown(results)
    extra, detail = completion.complete(store, question, results,
                                        max((r["id"] for r in results), default=-1) + 1, 0)
    after = shown(results + extra)
    out = {}
    for name, sel in (("off", base), ("on", after)):
        out[name] = {"writer": rev._hit(gold, [pid for pid, _ in sel]),
                     "passages": len(sel), "kchars": sum(n for _, n in sel) / 1000}
    out["added"] = float(bool(extra))
    out["detail"] = detail
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="")
    ap.add_argument("--run-list", type=Path,
                    help="file naming the saved agent runs to read plans from")
    args = ap.parse_args()
    s0 = get_settings()
    chunks = load_corpus(s0.raw_dir)
    gold, _ = rev.load_gold(chunks)
    plans = saved_plans(run_list=args.run_list)
    store = rev.open_store(rev.BASELINE, chunks)
    rag_subgraph.get_store = main_graph.get_store = lambda: store
    sets = {
        "dev": (yaml.safe_load(rev.SETS["dev"].read_text()), lambda q: plans.get(q["id"])),
        "heldout": (yaml.safe_load(rev.SETS["heldout"].read_text()),
                    lambda q: Counter({json.dumps(rubric_plan(q)): 1})),
    }
    report: dict = {}
    examples: list[str] = []
    for floor_name, floor in FLOORS.items():
        config._request.set(store.s.model_copy(update={
            "rerank_floor": floor, "max_rag_retries": 0, "grade_mode": "reranker"}))
        for set_name, (data, plans_for) in sets.items():
            per_q = {}
            for q in data["questions"]:
                g = gold[set_name].get(q["id"])
                counter = plans_for(q)
                if not g or not counter:
                    continue
                total = sum(counter.values())
                acc: dict = defaultdict(float)
                for plan_json, n in counter.items():
                    results = asyncio.run(run_plan(q["question"], json.loads(plan_json),
                                                   data["as_of"], validate=set_name != "dev"))
                    r = score(g["gold"], results, store, q["question"])
                    for arm in ("off", "on"):
                        for m, v in r[arm].items():
                            acc[f"{arm}.{m}"] += v * n / total
                    acc["added"] += r["added"] * n / total
                    if r["added"] and floor_name == "floor 1.0" and len(examples) < 40:
                        examples.append(f"{set_name} {q['id']}: {r['detail']}")
                per_q[q["id"]] = dict(acc)
            report[f"{floor_name} / {set_name}"] = per_q
            m = {k: statistics.mean(v[k] for v in per_q.values()) for k in next(iter(per_q.values()))}
            p = rev.paired({k: {"w": v["off.writer"]} for k, v in per_q.items()},
                           {k: {"w": v["on.writer"]} for k, v in per_q.items()}, "w")
            print(f"{floor_name:9} {set_name:7} n={len(per_q):2}  writer off {m['off.writer']:.3f} "
                  f"-> on {m['on.writer']:.3f} ({p['delta']:+.3f} [{p['lo']:+.3f}, {p['hi']:+.3f}] "
                  f"{p['wins']}/{p['losses']})  passages {m['off.passages']:.1f} -> "
                  f"{m['on.passages']:.1f}  kchars {m['off.kchars']:.1f} -> {m['on.kchars']:.1f}  "
                  f"added {m['added']:.2f}", flush=True)
    print("\nCompletion examples (floor 1.0):")
    for e in examples:
        print(" ", e)
    rev.OUT.mkdir(exist_ok=True)
    out = rev.OUT / f"plan-replay{'-' + args.tag if args.tag else ''}.json"
    out.write_text(json.dumps({"per_question": report, "examples": examples}, indent=1))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    sys.exit(main())
