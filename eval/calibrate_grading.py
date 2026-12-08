"""Calibrate adaptive grading: how well does the cross-encoder score predict the LLM
grader's relevance decision?

  uv run python eval/calibrate_grading.py eval/results/agent-v3.json

Pairs every reranked passage (citation, score) with the LLM grade that followed it in
the same RAG run, then reports, per threshold, the agreement and how many grading calls
adaptive mode would skip. Needs a run graded by the LLM (GRADE_MODE=llm), e.g.
eval/results/agent-v3.json or agent-final-llmgrade.json.

Limitation: grades are matched by citation, so two chunks of the same article in one
top-5 share the LLM's label for that citation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def pairs_from(rows: list[dict]) -> tuple[list[tuple[float, bool]], list[list[tuple[float, bool]]]]:
    flat, runs = [], []
    for r in rows:
        top = None
        for e in r.get("trace", []):
            if e["graph"] != "rag":
                continue
            if e["node"] == "rerank":
                top = e.get("detail", {}).get("top", [])
            elif e["node"] == "grade" and top is not None:
                d = e.get("detail", {})
                if d.get("grading") == "llm":
                    rel = set(d.get("relevant", []))
                    run = [(float(s), c in rel) for c, s in top]
                    flat += run
                    runs.append(run)
                top = None
    return flat, runs


def main() -> None:
    rows = json.loads(Path(sys.argv[1]).read_text())["rows"]
    flat, runs = pairs_from(rows)
    pos = sum(1 for _, y in flat if y)
    print(f"{len(flat)} graded passages in {len(runs)} RAG runs, {pos} judged relevant by the LLM\n")
    print("thr   | P(LLM relevant | score>=thr) | share of LLM-relevant above thr")
    for thr in (-2, 0, 1, 2, 3, 4, 5, 6):
        above = [y for s, y in flat if s >= thr]
        prec = sum(above) / len(above) if above else float("nan")
        rec = sum(above) / pos if pos else float("nan")
        print(f"{thr:5} | {prec:28.2f} | {rec:.2f}")
    print("\naccept thr | runs where adaptive skips the LLM | agreement with LLM on those runs (floor 0)")
    for acc in (2, 3, 4, 5, 6):
        skipped, agree, total = 0, 0, 0
        for run in runs:
            if sum(1 for s, _ in run if s >= acc) >= 2:
                skipped += 1
                for s, y in run:
                    total += 1
                    agree += (s >= 0) == y
        share = skipped / len(runs) if runs else 0
        print(f"{acc:10} | {skipped:3}/{len(runs)} ({share:.0%}) | "
              f"{(agree / total if total else float('nan')):.2f}")


if __name__ == "__main__":
    main()
