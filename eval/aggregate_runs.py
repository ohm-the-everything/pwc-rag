"""Combine repeated eval runs: mean ± standard deviation per group, and how often each
question was fully correct. One run of 16 questions moves by a question or two between
repeats; this shows how much.

    uv run python eval/aggregate_runs.py "grounded=results/agent-pod-grounded-r*.json" \
                                         "free-text=results/agent-pod-free-text-r*.json"
"""

import glob
import json
import statistics as stats
import sys
from pathlib import Path

HERE = Path(__file__).parent
METRICS = [  # (key, label, format)
    ("fully_correct_n", "fully correct (in scope)", "{:.1f}"),
    ("facts_coverage", "facts coverage", "{:.3f}"),
    ("contradiction_rate", "contradictions", "{:.3f}"),
    ("invalid_citation_rate", "invalid citations", "{:.3f}"),
    ("ungrounded_rate", "answers with unsourced figures", "{:.3f}"),
    ("verifier_give_up", "verifier give-ups", "{:.3f}"),
    ("answers_with_removed_claims", "answers with removed claims", "{:.2f}"),
    ("latency_p50_s", "p50 latency (s)", "{:.1f}"),
    ("completion_tokens_mean", "output tokens / question", "{:.0f}"),
    ("llm_calls_mean", "LLM calls / question", "{:.2f}"),
]


def load(pattern: str) -> list[dict]:
    runs = []
    for path in sorted(glob.glob(str(HERE / pattern))):
        data = json.loads(Path(path).read_text())
        if "rows" in data and "summary" in data:
            runs.append(data)
        else:
            print(f"skipping {Path(path).name} (no answer rows)", file=sys.stderr)
    if not runs:
        sys.exit(f"no answer runs match {pattern}")
    return runs


def num(v):
    if isinstance(v, dict):  # some metrics are {"rate": .., ...}
        v = v.get("rate", v.get("mean"))
    return v if isinstance(v, (int, float)) else None


def main() -> None:
    groups = {}
    for arg in sys.argv[1:]:
        name, pattern = arg.split("=", 1)
        groups[name] = load(pattern)

    if not groups:
        sys.exit("usage: aggregate_runs.py NAME=GLOB [NAME=GLOB ...]")

    out = ["| metric | " + " | ".join(f"{g} (n={len(r)})" for g, r in groups.items()) + " |",
           "|---|" + "---|" * len(groups)]
    for key, label, fmt in METRICS:
        cells = []
        for runs in groups.values():
            vals = [x for x in (num(r["summary"].get(key)) for r in runs) if x is not None]
            if not vals:
                cells.append("–")
                continue
            sd = stats.stdev(vals) if len(vals) > 1 else 0.0
            cells.append(f"{fmt.format(stats.mean(vals))} ± {fmt.format(sd)} "
                         f"[{fmt.format(min(vals))}–{fmt.format(max(vals))}]")
        out.append(f"| {label} | " + " | ".join(cells) + " |")

    # Out-of-scope questions have no required facts. Their success is a correct refusal.
    by_group = {name: [{row["id"]: row for row in run["rows"]} for run in runs]
                for name, runs in groups.items()}
    ids = dict.fromkeys(qid for runs in by_group.values() for rows in runs for qid in rows)
    out += ["", "Per question (passed / scored runs, correct refusal for out-of-scope questions):", "",
            "| question | " + " | ".join(groups) + " |", "|---|" + "---|" * len(groups)]
    for qid in ids:
        cells = []
        for runs in by_group.values():
            rows = [run[qid] for run in runs if qid in run]
            scores = [r["guard_ok"] if r["category"] == "out_of_scope" else r.get("fully_correct")
                      for r in rows]
            ok = [score for score in scores if score is not None]
            cells.append((f"{sum(ok)}/{len(ok)}" + ("" if all(ok) else " ⚠")) if ok else "–")
        out.append(f"| {qid} | " + " | ".join(cells) + " |")
    print("\n".join(out))


if __name__ == "__main__":
    main()
