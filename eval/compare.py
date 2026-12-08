"""Side-by-side table of evaluation runs: `uv run python eval/compare.py agent-final baseline ...`"""

import json
import sys
from pathlib import Path

RES = Path(__file__).parent / "results"
METRICS = [
    ("fully_correct", "questions fully correct", "{:.0%}"),
    ("facts_coverage", "required facts covered", "{:.0%}"),
    ("guard_accuracy", "guard accuracy (18)", "{:.0%}"),
    ("evidence_recall", "gold provisions in evidence", "{:.2f}"),
    ("citation_recall", "gold provisions cited", "{:.2f}"),
    ("invalid_citation_rate", "answers with invalid citations", "{:.0%}"),
    ("tool_precision", "tool selection precision", "{:.2f}"),
    ("tool_recall", "tool selection recall", "{:.2f}"),
    ("tool_args_exact", "tool arguments exact", "{:.2f}"),
    ("verifier_accept", "verifier accepted first answer", "{:.0%}"),
    ("llm_calls_mean", "LLM calls / question", "{:.1f}"),
    ("latency_p50_s", "latency p50 (s, sequential)", "{:.1f}"),
    ("latency_max_s", "latency max (s)", "{:.1f}"),
]


def main() -> None:
    runs = {t: json.loads((RES / f"{t}.json").read_text())["summary"] for t in sys.argv[1:]}
    print("| metric | " + " | ".join(runs) + " |")
    print("|---|" + "---|" * len(runs))
    for key, label, fmt in METRICS:
        cells = [fmt.format(s[key]) if s.get(key) is not None else "–" for s in runs.values()]
        print(f"| {label} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
