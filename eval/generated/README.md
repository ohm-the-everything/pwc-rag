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

Status: NOT YET USED for any reported result. Next steps: apply or verify each reviewer
"fix", drop rejects, spot-check a sample by hand, then report these questions as their own
stratum, separately from the hand-written held-out set, keeping part of them held out.
They were written by an LLM: that is disclosed wherever they are used.
