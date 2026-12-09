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
    ("fully_correct_n", "fully correct (of 16)", "{:.1f}"),
    ("facts_coverage", "facts coverage", "{:.3f}"),
    ("contradiction_rate", "contradictions", "{:.3f}"),
    ("invalid_citation_rate", "invalid citations", "{:.3f}"),
    ("ungrounded_rate", "answers with unsourced figures", "{:.3f}"),
    ("verifier_give_up", "verifier give-ups", "{:.3f}"),
    ("answers_with_removed_claims", "answers with removed claims", "{:.2f}"),
    ("latency_p50_s", "p50 latency s (8 at once)", "{:.1f}"),
    ("completion_tokens_mean", "output tokens / question", "{:.0f}"),
    ("llm_calls_mean", "LLM calls / question", "{:.2f}"),
]


def load(pattern: str) -> list[dict]:
    files = sorted(glob.glob(str(HERE / pattern)))
    if not files:
        sys.exit(f"no files match {pattern}")
    return [json.loads(Path(f).read_text()) | {"_file": Path(f).name} for f in files]


def num(v):
    if isinstance(v, dict):  # some metrics are {"rate": .., ...}
        v = v.get("rate", v.get("mean"))
    return v if isinstance(v, (int, float)) else None


def main() -> None:
    groups = {}
    for arg in sys.argv[1:]:
        name, pattern = arg.split("=", 1)
        groups[name] = load(pattern)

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

    ids = [row["id"] for row in next(iter(groups.values()))[0]["rows"]]
    out += ["", "Fully correct, per question (runs passed / runs):", "",
            "| question | " + " | ".join(groups) + " |", "|---|" + "---|" * len(groups)]
    for qid in ids:
        cells = []
        for runs in groups.values():
            ok = [next(r for r in run["rows"] if r["id"] == qid)["fully_correct"] for run in runs]
            cells.append(f"{sum(ok)}/{len(ok)}" + ("" if all(ok) else " ⚠"))
        out.append(f"| {qid} | " + " | ".join(cells) + " |")
    print("\n".join(out))


if __name__ == "__main__":
    main()
