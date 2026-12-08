"""Side-by-side table of evaluation runs.

  uv run python eval/compare.py agent-review-fixes-2 baseline-v2
  uv run python eval/compare.py agent-final.rescored baseline.rescored   # rubric v2 scores

Takes run names under eval/results (without .json). Retrieval-only runs have no answer
metrics and are skipped with a note.
"""

import json
import sys
from pathlib import Path

RES = Path(__file__).parent / "results"


def pct(x):
    return f"{x:.0%}"


def num(digits):
    return lambda x: f"{x:.{digits}f}"


def as_is(x):
    return str(x)


METRICS = [
    ("fully_correct_n", "questions fully correct (of in-scope)", as_is),
    ("facts_coverage", "required facts covered", pct),
    ("contradiction_rate", "answers with a contradiction", pct),
    ("out_of_scope_refused", "out-of-scope refused", as_is),
    ("evidence_recall", "gold provisions shown to the synthesizer", num(2)),
    ("citation_recall", "gold provisions cited", num(2)),
    ("invalid_citation_rate", "answers with invalid citations", pct),
    ("tool_precision", "tool calls correct (of calls made)", as_is),
    ("tool_recall", "expected tool calls made", as_is),
    ("tool_args_exact", "tool arguments exact", as_is),
    ("verifier_first_pass_accept", "verifier accepted first answer", pct),
    ("verifier_give_up", "answers returned with a caveat", pct),
    ("llm_calls_mean", "LLM calls / question", num(1)),
    ("completion_tokens_mean", "output tokens / question", num(0)),
    ("latency_p50_s", "latency p50 (s, sequential)", num(1)),
    ("latency_max_s", "latency max (s)", num(1)),
]


def main() -> None:
    runs = {}
    for t in sys.argv[1:]:
        data = json.loads((RES / f"{t}.json").read_text())
        if "summary" not in data:
            print(f"(skipping {t}: no answer metrics, e.g. a retrieval-only run)")
            continue
        runs[t] = data["summary"]
    print("| metric | " + " | ".join(runs) + " |")
    print("|---|" + "---|" * len(runs))
    for key, label, fmt in METRICS:
        cells = [fmt(s[key]) if s.get(key) is not None else "–" for s in runs.values()]
        print(f"| {label} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
