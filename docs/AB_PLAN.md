# End-to-end A/B plan (step 7)

One pod session, fixed before the run. It compares the system before the review and build
work with the final system, and decides the reranker floor on answers, not on retrieval.

## Why the floor is in the A/B

The passage-level retrieval eval (`eval/retrieval_eval.py`, results in
`eval/results/retrieval-passages-*.md`, see EVAL_JOURNAL "Passage-level retrieval eval")
found that the reranker floor of 1.0 drops gold passages the reranker already ranked in
its top 5. On the dev planner queries, gold reaching the writer goes from 0.660 at 1.0 to
0.747 at −2 and 0.765 with no floor, at a cost of about one passage (+1k characters) per
search. Retrieval cannot price the other side of that trade:

- the floor triggers the rewrite-and-retry loop (fewer than `min_relevant` passages above
  it); with no floor that loop never runs;
- with no floor, the writer always receives five passages, also when nothing relevant was
  found, and searches in one plan share the ~7.7k-character context budget;
- a 9B writer can answer worse with more, noisier context.

The embedding model and reranker stay as they are: no embedding beat bge-small, and the
reranker gains were small or came with a large latency cost (bge-reranker-v2-m3, ~30x
slower). MiniLM-L12 is an optional arm.

## Arms

All arms run on the Mac against the pod's Ollama; an arm is a commit plus environment
variables, recorded in each result's `meta.settings`.

| Arm | Code | Environment | Tag prefix |
|---|---|---|---|
| A before | tag `ab-before` (47dc238), separate worktree | none (floor 1.0) | `ab-a` |
| B final | final commit | none (floor 1.0) | `ab-b` |
| C final, floor −2 | final commit | `RERANK_FLOOR=-2` | `ab-c` |
| D final, no floor | final commit | `RERANK_FLOOR=-10` (lowest accepted; matches no floor in the retrieval eval) | `ab-d` |
| E optional | final commit | `RERANK_MODEL=Xenova/ms-marco-MiniLM-L-12-v2 RERANK_FLOOR=-10` | `ab-e` |

Run E only if the spend after A–D leaves room under the budget.

## Runs

- Free text: 5 runs per arm on each of `eval/questions.yaml` (18, incl. 2 out of scope),
  `eval/heldout.yaml` (52: 38 novel, 14 paraphrase, incl. 4 out of scope) and
  `eval/external.yaml` (20).
- Grounded: 3 runs on the held-out set, for A, B and the chosen floor arm only.
- Interleave the arms run by run (A1 B1 C1 D1 A2 …), so pod drift and time-of-day load hit
  all arms alike.
- Command per run, always with the **current** `scripts/runpod.sh` (the `ab-before` copy
  ignores the questions file and would silently run the dev set):
  - arms B–E: `RERANK_FLOOR=-2 scripts/runpod.sh eval <pod> ab-c free-text <r> <r> 8 eval/heldout.yaml`
  - arm A: `git worktree add ../pwc-rag-ab-before ab-before`, then
    `EVAL_ROOT=../pwc-rag-ab-before scripts/runpod.sh eval <pod> ab-a free-text <r> <r> 8 eval/heldout.yaml`
    (its `run_eval.py` supports `--questions`; results land in the worktree's `eval/results`).
- Arm A's answers are scored with its own, older rubric: rescore them with the current
  question files (`run_eval.py rescore`) before any comparison.

## Decision rule

- Primary metric: fully correct answers on the held-out **novel** stratum, compared per
  question with paired statistics (`eval/aggregate_runs.py`).
- A floor arm (C or D) replaces 1.0 only if its paired difference against B on the
  primary metric is positive with a CI that does not cross zero, **and**:
  - every out-of-scope question is still refused (dev q17–q18, held-out refusals);
  - contradictions and ungrounded figures do not rise on any set;
  - dev and external fully correct do not fall by more than the primary gain.
- If C and D both qualify and their difference is within noise, choose C (−2): smaller
  context, and the retry loop still has a threshold.
- A against the final arm is reported as the overall result of the build work.

## Budget

Earlier estimate for two arms: about USD 2–3. With four arms, about USD 4–6 on a community
RTX 4090; total RunPod spend so far ~USD 1.23 of the USD 15 cap. Stop pods as soon as the
batch ends and report the spend.

## How it ran (10 December 2026)

Results and the decision are in `docs/EVAL_JOURNAL.md` ("End-to-end A/B on rented GPUs").
Arms A–D ran as planned; arm E was not run. Two deviations from the plan:

- **One round per pod.** Instead of one pod running all rounds, five pods ran one round
  each (`IDX=… A_IDX=… scripts/ab_run.sh <pod> <r> <r>`), with all four arms interleaved
  on the same pod. Arm comparisons within a round are therefore on the same hardware,
  and the hardware differs between rounds.
- **Grounded runs for all four arms.** They ran before the floor was decided (`MODE=grounded
  SETS=eval/heldout.yaml scripts/ab_run.sh …`), which avoided waiting and cost about USD 0.30
  more.

Decision: no floor arm met the rule, so the floor stays at 1.0. The A/B also exposed a
planner regression (q01, Annex III vs Annex I), fixed and verified afterwards.
