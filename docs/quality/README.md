# Deterministic module quality

The original 92 tests passed at `475a620`. The expanded suite passed 133 tests at `bc170b1`. Both snapshots use the same six production modules and the full repository test suite. Each mutant runs in a private copy with that copy's `src` first on the import path.

| Metric | Before | After |
| --- | ---: | ---: |
| Functions measured | 56 | 60 |
| Maximum CRAP | 34.82 | 9.00 |
| Mean CRAP per function | 5.47 | 4.03 |
| Functions with CRAP ≥ 10 | 7 | 0 |
| Dryer pairs at similarity ≥ 0.80 | 0 | 0 |
| Scoped statements covered | 450/492 (91.5%) | 521/521 (100%) |
| All-site mutation score | 133/215 (61.9%) | 200/204 (98.0%) |
| All-site survivors | 82 | 4 |
| LCOV-filtered mutation score | 127/191 (66.5%) | 193/197 (98.0%) |
| LCOV-filtered survivors / skipped sites | 64 / 24 | 4 / 7 |

Means use the higher-precision per-function values in Crapper's EDN snapshot. Dryer uses its default size filters of four lines and 20 normalized nodes. Mutation score is kills divided by executed sites. The all-site run also exercises operators on physical continuation lines that coverage.py attributes to a different line in the same statement. All seven such sites in the final filtered report were killed in the all-site run.

Raw outputs include the [baseline CRAP](before/crapper.txt), [duplication](before/dryer.txt), [filtered mutations](before/mutator.txt) and [all mutations](before/mutator-all-sites.txt), with corresponding [final CRAP](after/crapper.txt), [duplication](after/dryer.txt), [filtered mutations](after/mutator.txt) and [all mutations](after/mutator-all-sites.txt).

## Survivor review

All four remaining sites are in `src/aiact/grounding.py`. Each replacement returns the same observable result for every input that reaches it.

| Line | Mutation | Why it survives |
| ---: | --- | --- |
| 364 | `maxsplit=1` → `maxsplit=0` | Unlimited splitting can produce more fields. The condition checker reads only the text before the first separator. |
| 370 | `m.group(0)` → `m.group(1)` | The first capturing group encloses the entire condition phrase. The surrounding word boundary consumes no characters. |
| 406 | `colon < 0` → `colon <= 0` | Only a colon at offset zero takes a different path. Its empty lead contains no exception marker, so either path returns `None`. |
| 406 | `colon < 0` → `colon < 1` | The colon offset is an integer. This has the same effect as the preceding mutant. |

## Behavior fixes

- `src/aiact/grounding.py:205` (original lookup at line 204). Article 25(2) and (4) were absent from the operator tier, so the checker accepted the prohibited-practice cap when it was attributed to either paragraph. Both regressions first returned an empty diagnosis. The added cases also check the correct cap and paragraph 1. The bundled amendment adds exactly those two paragraphs. [Omnibus Article 1(38)(b)](../../data/raw/omnibus_2026_1744.md#L961)
- `src/aiact/tools/deadlines.py:129` (original status strings at lines 133 and 136). Both calculator statuses displayed “1 days” one day before the date. Both regression cases failed on the plural and now pass with “1 day”. The day-zero tests also check that an application date has taken effect while a compliance deadline still allows that day.

## Action log

1. Read the ub-mode rules and the three upstream READMEs. Installed the companion tools together in an external temporary environment. Selected language pack 1.29.0 after 0.13.0 and 2.1.0 failed to export the parser download API that these revisions import.
2. Captured full-suite LCOV and analyzed an archive of the original commit. Seven functions met the CRAP threshold and 42 scoped statements were unexecuted. Dryer returned zero candidates. Ran Mutator again without its LCOV filter to measure every site in the starting source.
3. Pinned exact evidence text, citable labels, failed subtasks, historical score rows, tool-call counts and argument matching. Extracted search passage rendering and grouped the scope-dependent score fields. Ran focused tests before and after the structural changes.
4. Captured tier diagnostics, monetary tolerances, invalid calendar dates, quote boundaries and condition retention. Resolved each cited provision once so the tier check and its explanation use the same collection. Tested retrieval heading normalization directly.
5. Separated the relief provision from fine calculation and tested the explanation as well as the amount. Reproduced and fixed both behavior bugs above. Ran the full suite and Ruff.
6. Used surviving mutants to sharpen checks for a repeated lead claim, verifier events counted as planner calls and a false omission marker on a verbatim excerpt. Reproduced the extra ellipsis against an isolated mutant.
7. Regenerated coverage, CRAP, duplication and both mutation reports from the final source and tests. Reviewed each surviving site and checked `uv run pytest -q` and `uv run ruff check .`.

## Reproduction

The runs used macOS arm64, CPython 3.12.16, uv 0.13.13, pytest 9.2.0, pytest-cov 7.1.0, coverage.py 7.18.0, Ruff 0.17.6, tree-sitter 0.27.0 and tree-sitter-language-pack 1.29.0. All three upstream projects declare version 0.1.0. The Git revisions below identify the actual builds.

Run these commands in Bash from the repository root. They leave reports in a temporary directory. The project lockfile supplies the application and test dependencies.

```bash
set -eu
repo=$PWD
work=$(mktemp -d)
for name in crapper dryer mutator; do
    git clone -q "https://github.com/unclebob/$name" "$work/$name"
done
git -C "$work/crapper" checkout -q fdd0c01387e4211c74b23c2cdd11c06d90883838
git -C "$work/dryer"   checkout -q ad371d460854b937039410d2c3889a4da94a753a
git -C "$work/mutator" checkout -q 264dc965fa79b60942018143e7e323b517635a69
uv venv --python 3.12.16 "$work/tools"
bin="$work/tools/bin"
uv pip install --python "$bin/python" "$work/crapper" "$work/dryer" "$work/mutator" \
    'tree-sitter==0.27.0' 'tree-sitter-language-pack==1.29.0'

measure() (
    revision=$1
    stage=$2
    tree="$work/$stage"
    out="$work/reports/$stage"
    mkdir -p "$tree" "$out"
    git -C "$repo" archive "$revision" | tar -x -C "$tree"
    cd "$tree"
    uv sync --locked --python 3.12.16
    mkdir -p target/coverage/python
    uv run --with 'pytest-cov==7.1.0' --with 'coverage==7.18.0' pytest -q \
        --cov=aiact --cov-report=lcov:target/coverage/python/lcov.info \
        --cov-report=term-missing > "$out/pytest-coverage.log"
    rg '^src/aiact/(grounding|scoring|evidence|retrieval/query|tools/)' \
        "$out/pytest-coverage.log" > "$out/coverage.txt"

    files=(src/aiact/{grounding,scoring,evidence,retrieval/query,tools/fines,tools/deadlines}.py)
    "$bin/crapper" --use-existing-coverage "${files[@]}" > "$out/crapper.txt"
    cp .metrics/crap.edn "$out/crapper.edn.txt"
    "$bin/dryer" --threshold 0.80 "${files[@]}" > "$out/dryer.txt"

    # Import the worker's source, and keep bytecode from leaking between mutants.
    cmd="env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src '$tree/.venv/bin/python' -B -m pytest -q -x -p no:cacheprovider"
    mutate() {
        "$bin/mutator" --mutate-all --timeout-factor 60 --max-workers 6 \
            --test-command "$cmd" "$1" "${files[@]}" > "$out/$2" 2>&1 || test "$?" -eq 3
    }
    mutate --use-existing-coverage mutator.txt
    mutate --no-coverage mutator-all-sites.txt
)
measure 475a620 before
measure bc170b1 after

uv run pytest -q
uv run ruff check .
```

Mutator exit 3 records survivors. An unsuccessful baseline or worker probe exits 2 and fails the reproduction command. The per-site reports identify every replacement and its outcome.
