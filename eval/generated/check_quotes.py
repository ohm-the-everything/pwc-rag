"""Check generated question files: YAML parses, ids are unique, and every '# source:' quote
is a verbatim substring of its law text. Run from the repo root:

    uv run python eval/generated/check_quotes.py eval/generated/gen-*.yaml
"""

import re
import sys
from pathlib import Path

import yaml

LAW = {"AI Act": Path("data/raw/ai_act_2024_1689.md"),
       "Omnibus": Path("data/raw/omnibus_2026_1744.md")}
SOURCE = re.compile(r'\s*# source: (AI Act|Omnibus)[^:]*: "(.*)"\s*$')


def norm(text: str) -> str:
    text = text.replace(" ", " ").replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", text).lower()


def main() -> None:
    law = {k: norm(p.read_text()) for k, p in LAW.items()}
    failed = False
    for name in sys.argv[1:]:
        path = Path(name)
        bad = total = 0
        for line in path.read_text().splitlines():
            if m := SOURCE.match(line):
                total += 1
                if norm(m[2]) not in law[m[1]]:
                    bad += 1
                    print("MISSING:", line.strip()[:120])
        ids = [q["id"] for q in yaml.safe_load(path.read_text())["questions"]]
        print(f"{path.name}: {len(ids)} questions, {len(set(ids))} unique ids; "
              f"{total} quotes, {bad} not found")
        failed |= bool(bad) or len(ids) != len(set(ids))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
