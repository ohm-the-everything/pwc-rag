"""Combine repeated eval runs: mean ± standard deviation per group, and how often each
question was fully correct. One run of 16 questions moves by a question or two between
repeats; this shows how much.

    uv run python eval/aggregate_runs.py "grounded=results/agent-pod-grounded-r*.json" \
                                         "free-text=results/agent-pod-free-text-r*.json"
"""

import argparse
import glob
import json
import math
import random
import statistics as stats
import sys
from itertools import combinations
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
        if path.endswith(".rescored.json") and not pattern.endswith(".rescored.json"):
            continue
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


def rubric(run):
    meta = run.get("meta", {})
    return meta.get("rescore_questions", meta)


def _backend_sig(run: dict) -> tuple[str | None, str | None, str | None]:
    """Identify backend, model, and precision so incompatible engines are not mixed."""
    meta = run.get("meta") or {}
    s = meta.get("settings") or {}
    backend = meta.get("backend") or s.get("llm_backend")
    model = meta.get("model_id") or (
        s.get("openai_model") if backend == "openai" else s.get("ollama_model")
    )
    return (backend, model, meta.get("precision"))


def pass_rates(runs):
    scores, strata = {}, {}
    for run in runs:
        for row in run["rows"]:
            qid = row["id"]
            value = row.get("guard_ok") if row["category"] == "out_of_scope" else row.get("fully_correct")
            if value is not None:
                scores.setdefault(qid, []).append(value)
                stratum = row.get("stratum", "unstratified")
                if qid in strata and strata[qid] != stratum:
                    raise SystemExit("inconsistent strata; rescore all runs first")
                strata[qid] = stratum
    return {qid: stats.mean(values) for qid, values in scores.items()}, strata


def paired_summary(a, b, ids):
    differences = [b[q] - a[q] for q in ids]
    rng = random.Random(0)
    boot = sorted(stats.mean(rng.choices(differences, k=len(ids))) for _ in range(10000))
    # Exact two-sided sign test on per-question pass-rate differences; ties excluded.
    positive = sum(d > 0 for d in differences)
    negative = sum(d < 0 for d in differences)
    n = positive + negative
    p = min(1.0, 2 * sum(math.comb(n, k) for k in range(min(positive, negative) + 1)) / 2**n)
    flipped = [q for q in ids if (a[q] > .5) != (b[q] > .5)]
    return (f"n={len(ids)}, delta={stats.mean(differences):.3f}, "
            f"95% CI [{boot[249]:.3f}, {boot[9749]:.3f}], sign-test p={p:.5g}; "
            f"flipped: {', '.join(flipped) or 'none'}")


def paired_reports(groups, allow_mixed_backend: bool = False):
    out = ["", "Paired bootstrap over questions (10,000 samples, seed 0); "
           "sign test on pass-rate differences; flips use strict majority (>50%)."]
    for (an, ar), (bn, br) in combinations(groups.items(), 2):
        hashes = {rubric(r).get("questions_sha256") for r in ar + br}
        if None in hashes or len(hashes) != 1:
            raise SystemExit("Cannot compare missing/different questions_sha256 rubrics; rescore all runs first")
        if not allow_mixed_backend and len({_backend_sig(r) for r in ar + br}) > 1:
            raise SystemExit(
                f"Cannot compare mixed backends/models/precisions between {an} and {bn}; "
                "pass --allow-mixed-backend to override"
            )
        a, sa = pass_rates(ar)
        b, sb = pass_rates(br)
        if not a or a.keys() != b.keys() or sa != sb:
            raise SystemExit("Cannot pair different scored questions/strata; rescore a common question set first")
        name = rubric(ar[0]).get("questions_file", "set")
        strata = {"all": sorted(a)}
        refusals = {row["id"] for run in ar for row in run["rows"] if row["category"] == "out_of_scope"}
        in_scope = sorted(a.keys() - refusals)
        if 0 < len(in_scope) < len(a):
            strata["in_scope"] = in_scope
        for stratum in sorted(set(sa.values()) - {"unstratified"}):
            strata[stratum] = sorted(q for q in a if sa[q] == stratum)
        for stratum, ids in strata.items():
            out.append(f"{name} / {stratum}: paired {bn} - {an}: " + paired_summary(a, b, ids))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--allow-mixed-backend", action="store_true",
                    help="allow aggregating or comparing runs from different backends/models/precisions")
    ap.add_argument("groups", nargs="+", metavar="NAME=GLOB")
    args = ap.parse_args()

    groups = {}
    for arg in args.groups:
        name, pattern = arg.split("=", 1)
        groups[name] = load(pattern)

    for name, runs in groups.items():
        hashes = {rubric(r).get("questions_sha256") for r in runs}
        if len(hashes) > 1:
            sys.exit(f"{name}: mixed rubrics; rescore all runs first")
        if not args.allow_mixed_backend and len({_backend_sig(r) for r in runs}) > 1:
            sys.exit(f"{name}: mixed backends/models/precisions; pass --allow-mixed-backend to override")
    paired = paired_reports(groups, allow_mixed_backend=args.allow_mixed_backend) if len(groups) > 1 else []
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
    print("\n".join(out + paired))


if __name__ == "__main__":
    main()
