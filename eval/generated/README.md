# Claude-written evaluation questions (work in progress)

Written on 10 December 2026 by blind Claude subagents that read only the two law texts in
`data/raw/` (no code, no eval files, no results), so the questions are not shaped by knowledge
of the system under test. Same format and rubric fields as `eval/questions.yaml`, with
`stratum: claude`.

| File | Ids | Area |
|---|---|---|
| `gen-sample.yaml` | g01-g10 | mixed sample, reviewed first |
| `gen-A.yaml` | g101-g150 | high-risk classification, operator obligations |
| `gen-B.yaml` | g201-g250 | definitions, scope, prohibited practices, transparency, GPAI, sandboxes |
| `gen-C.yaml` | g301-g350 | fines, application dates, governance, incidents, remedies |

Checks so far:
- Every `# source:` quote is a verbatim substring of the law text (checked by code).
- Independent review by another model family (Google), `eval/review_questions.py`:
  Gemini 4 Neon through the Antigravity CLI for all files; Gemma 4 31B and Gemini 3.1 Pro
  (API) for the sample. Verdicts per question are in `*.review-*.jsonl`.

Status (14 December 2026): ready for scoring, not yet used for a reported result.

- The Neon triage (`triage.md`) was applied: 9 questions dropped, 100 edited, 151 remain.
- Astra reviewed the edits twice against the law texts; Neon fixed the findings (gold errors,
  correct answers that the rubric rejected, and wrong answers that one forbidden phrase can
  catch). Every reviewer example is a regression test in `tests/test_generated_questions.py`.
- Keyword rubrics cannot judge reasoning. Seven questions are known to be rubric-limited
  (some wrong answers can still pass): g03, g102, g211, g213, g230, g244, g344. More
  generally, a fact check confirms that an answer states the right things, not that it
  reasons correctly; this holds for the hand-written sets too.

**Split.** `split.py` divides the 151 questions, stratified by category with a fixed seed, into
`claude-dev.yaml` (77, for tuning and failure analysis) and `claude-locked.yaml` (74, run
only to report results; its failures are not read while changing the system). Run with
`--questions eval/generated/claude-dev.yaml`. Results name the set, e.g.
`agent-claude-dev-<tag>.json`.

These questions were written by an LLM; that is disclosed wherever they are used.
