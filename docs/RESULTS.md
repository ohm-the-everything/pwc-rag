# Detailed results

The README shows one table, for the current code. This page keeps the rest: how to read the
numbers, the comparison with plain RAG, the earlier systems and the limitations. Each
section says which version of the code it measured. The full record, run by run, is
[EVAL_JOURNAL.md](EVAL_JOURNAL.md).

**What to keep in mind when reading the numbers.**
* The 18 development questions were used throughout development, so scores on them are
  optimistic. Step 7 used accuracy on the 38 novel held-out questions as the primary
  metric for choosing the reranker floor. The original floor of 1.0 stayed in place.
  Failures on the external set informed the two step 8 fixes. The later amendment,
  deadline and fine fixes came from held-out failures. Future held-out results are
  **partly in-sample**. The step 7 and step 8 tables below use saved answers generated before those fixes.
* One run of 16 questions moves by ±1 from run to run. Repeated runs (5–10 per
  configuration, on a rented GPU) are in the journal, with mean, spread and range.
* Each number in this project's documents has its result file in `eval/results/` or
  `loadtest/results/`. Each run records its commit, the hash of its question set and its
  settings.

<a id="agent-or-plain-rag-measured"></a>
## Agent or plain RAG (step 8)

Measured on 11 December 2026, before the later fixes; the README has the newer numbers.

The brief
asks for an agentic architecture; to test whether it pays for its cost, step 8
compared three systems on all 90 questions (5 interleaved rounds each, rented GPUs,
free-text mode). All three used the same model, retriever and reranker. "Plain RAG" is
one retrieval on the question and one writer call, with no guard, planner, tools,
evidence completion or verifier.

| mean of 5 rounds | agent G | **agent J (step 8)** | plain RAG |
|---|---|---|---|
| dev, fully correct (of 16) | 15.8 | **15.6** | 8.6 |
| held-out, fully correct (of 48) | 38.2 | **40.2** | 33.6 |
| external benchmark, fully correct (of 20) | 13.4 | **17.6** | 16.6 |
| held-out answers stating a figure found in no source | 0% | **0%** | 16% |
| held-out answers citing a provision not in the evidence | 3.8% | 6.7% | 7.5% |
| held-out median latency / LLM calls per question | 21 s / 4.2 | 26 s / 4.8 | 3 s / 1.0 |

* **Where the agent wins:** fines, dates, amendments and multi-part questions. On the
  48 in-scope held-out questions, agent J leads plain RAG by 0.138 per
  question (paired bootstrap, 95% CI [0.004, 0.275]). Including four refusal tests
  that plain RAG always fails raises the lead to 0.204 [0.065, 0.346]. Plain RAG
  invents an amount or date in about one answer in six. The agent's checks remove those.
* **Where it does not:** simple one-article lookups. On the external benchmark, which
  is mostly such questions, plain RAG beat the agent before fixes (16.6 vs 13.4; not
  significant). Two agent faults caused most of the gap. The guard refused an
  importer's storage and transport question as off-topic. The planner's rewritten
  query named the wrong article for the regulatory-sandbox date, so the Omnibus
  amendment was never retrieved.
* **Routing simple questions to plain RAG was rejected.** We simulated sending every
  single-search plan to plain RAG, using the recorded answers. It gained on external
  (67 → 78 of 100 answers) but lost on dev (89 → 85 of 90) and held-out (211 → 198 of
  260). Many questions look simple but still need amendment linking or the verifier.
* **Two fixes instead.** The guard can no longer refuse a question that names an AI
  Act role or procedure, such as importer, deployer or notified body
  (`GUARD_ACT_TERMS`). The planner also searches with the user's own question, as
  plain RAG does, when the plan has room (`QUESTION_SEARCH`). External rose to 17.6
  (+0.21 per question, CI [0.06, 0.38]). Dev and held-out intervals include zero. Both
  fixes came from external failures, so part of that gain is in-sample. The held-out
  questions played no part in designing these two fixes. The extra search costs about
  0.5 LLM calls and 5 s at the median on held-out questions.
* **Conclusion.** Beyond meeting the brief, the agent is more accurate than plain RAG
  on held-out questions and avoids invented figures, at the cost of about 4–5 LLM
  calls and 7–9 times the latency per question. A production system could route simple
  lookups to a cheaper path, but only with a better signal than "the plan has one
  search".
* **Latency caveat.** The agent answered 8 questions at once and the plain-RAG script one at a
  time, so the latency ratio is overstated. The gap at equal load was not measured.

Journal: "Agent versus plain RAG (step 8)".

## Functional evaluation (18 questions, gold-labelled)

`eval/questions.yaml` has 16 in-scope questions (lookups, multi-part, fines, deadlines,
Omnibus-specific, one with missing facts) and 2 out-of-scope traps. Each has gold
provisions, expected tool calls with arguments, required facts, and checks for known
wrong statements, such as a fine cap paired with the wrong percentage (rubric v3).

To evaluate the other two sets, pass `--questions eval/heldout.yaml` (52 questions)
or `--questions eval/external.yaml` (20 published benchmark questions) to the agent
or baseline. Result filenames include `-heldout` or `-external`. Rescoring uses
the recorded question file unless overridden with `--questions`. For runs with
saved passages, it replays the recorded evidence limits, answer mode and amendment
selection policy for citation and figure checks. Use the development
set for further prompt and retrieval tuning. After a rubric fix, rescore all runs on that set.
[Held-out review sheet](HELDOUT_REVIEW.md) · [External review sheet](EXTERNAL_REVIEW.md)

Metrics are computed per node and end to end (`eval/run_eval.py`). Fact and
contradiction checks ignore Markdown emphasis, backticks and whitespace differences.
To reproduce the comparisons, run `uv run python eval/run_eval.py rescore` with the
original JSON files, then use explicit `*.rescored.json` patterns in
`eval/aggregate_runs.py`. The current citation checker also recognises lettered points,
lists and ranges ("Article 27(1)(a), (b)", "(a)-(g)"), spelled-out paragraphs
("paragraph 4", "para. 10") and subparagraph qualifiers. Every member must appear under the
cited parent in one contiguous passage the writer saw; when the text cannot settle it, the
citation counts as invalid.

**Agent J (step 8, saved answers).** 5 rounds on all sets, free text: dev 15.6 of 16, held-out
40.2 of 48, external 17.6 of 20. On held-out, 6.7% of answers cite a provision not in
the evidence and 17.8% carry a "not verified" note. The comparison with plain RAG is in
[Agent or plain RAG](#agent-or-plain-rag-measured). The step 7 tables below cover the
code before the architecture-review and step 8 fixes.

**Model comparison (same graph, same retrieval, current code).** Fully correct answers to
in-scope questions; agent / plain RAG. The shipped configuration is the local 9B model; the
other two are reference runs (EVAL_JOURNAL, 14 and 18 December 2026).

| Model | dev (16) | held-out (48) | external (20) | Claude-written locked (70) |
|---|---|---|---|---|
| **Qwen3.5-9B, local model** (H200, mean of 3-5 rounds) | **15.8 / 8.0** | **42.6 / 35.6** | **19.0 / 17.0** | **44.0 / 23.0** |
| Qwen3.8-Flash-Next, 2-3 bit (Strata, RTX PRO 6000, 1 round) | 16 / 8 | 45 / 37 | 19 / 16 | 59 / 26 |
| Claude Sonnet 5.5 (Claude Code CLI, 1 round) | 15 / 7 | 44 / 35 | not run | not run |

On the hand-written sets the 9B agent is within one or two questions of both larger models.
The larger open model pulls ahead on the harder Claude-written questions, where the 9B
verifier gives up more often. Sonnet was not run on Claude-written questions, to avoid a
model judging questions written by its own family.

**Earlier system, repeated runs (step 7 A/B, raw runs in `eval/results/ab-step7-runs.tar.gz`).**
Default mode (free text), GGUF model on rented GPUs, rescored with the current rubric.
"Final" is commit 78facc2, 5 interleaved rounds on five GPU types; "final + planner fix"
adds the Annex III/Annex I planner rule and has only 3 runs on one pod. The duration
rule added after it (journal, "Duration questions") was tested locally on dev and its
own development set only. The [A/B plan](AB_PLAN.md) used the novel held-out
questions to choose the reranker floor, which stayed at 1.0.

| | dev (16 in scope) | held-out (48 in scope) | external (20) |
|---|---|---|---|
| fully correct, final | 14.8 | 37.4 | 13.6 |
| fully correct, final + planner fix | 15.7 | 39.0 | 12.7 |
| answers with invalid citations, final / fix | 5.0% / 2.1% | 5.4% / 4.2% | 4.0% / 1.7% |
| answers returned with a "not verified" caveat (verifier give-ups), final / fix | 7.5% / 2.1% | 26.7% / 18.2% | 23.2% / 21.1% |
| required facts covered, final / fix | 97% / 99% | 85% / 88% | 82% / 83% |

For those two configurations on held-out and external, 2–5% of answers fail
the citation check and 18–27% go out with a "not verified" note. Across the
five held-out arms of the A/B (before, final, two floor variants, fix) these rates range
2.9–9.2% and 18.2–26.7%. In the opt-in quote-backed mode (held-out, 3 runs) invalid
citations fall to 0% and give-ups to 20.6%. Dev scores are optimistic: every change was
checked against those questions.

**Earlier single runs on dev only (Runs 7, 9 and 15, older code).** These are the runs
the development decisions were made on. They predate evidence completion and the A/B.
The table compares the quote-backed writer with two controls under the current rubric.

| | single-shot RAG | agent, LLM grading (Run 7) | **agent, quote-backed (Run 15)** |
|---|---|---|---|
| fully correct, rubric (of 16) | 9 | 12 | **15** |
| correct, human read of every answer (of 16) | – | – | **13** (+1 partly) |
| answers stating a figure found in no source (code check) | – ¹ | – ¹ | **1/16** ¹ |
| claims whose quote is not in the cited source (first drafts, then repaired) | – | – | 3/71 |
| fine caps tied to the wrong provision (code check) | 0 | 0 | **0** |
| contradictions found by the rubric (wrong fine-cap pairs, forbidden statements) | 0 | 2 | **0** |
| required facts covered | 71% | 91% | **97%** |
| questions needing a fine or a date, fully correct | 4/9 | 8/9 | **9/9** |
| out-of-scope refused | 0/2 | 2/2 | **2/2** |
| gold provisions shown / cited | 0.72 / 0.66 | 0.75 / 0.62 | 0.69 / 0.62 |
| tool calls correct / arguments exact | – | 9/11 / 9/10 | **10/10 / 10/10** |
| answers with invalid citations | 1/16 | 0/16 | **2/16** ¹ |
| answers returned with a "not verified" caveat | – | 2/16 | **0/16** |
| LLM calls / question | 1.0 | 6.2 | 4.1 |
| output tokens / question | – | – | 696 (Run 13 without quotes: 396) |
| latency p50 / max (sequential) | 7.3 s / 14.2 s | 15.0 s / 45.4 s | 18.7 s / 56.8 s |

The single-shot baseline is `baseline-v2` (Run 9 code). The LLM-grading column is Run 7.
¹ Runs before Run 11 saved only evidence labels, so their figures cannot be checked and
their citations are checked at label level. For Run 15, reconstructing evidence with
the later context limit omits amendments recorded in the original writer labels for
q08 and q16. This accounts for both citation flags and the date flag on q08.

**Grounding.** Two code checks (`aiact.grounding`), not the model's judgement:
* **Quote-backed claims** (`QUOTE_CLAIMS=true`, opt-in): the writer returns each
  statement with its source and a quote copied from it. Code checks the quote is in
  that source word for word (ignoring case, punctuation and plurals). A claim whose
  quote is not found gets one repair, then is removed. The UI shows every claim next to
  its quote. It is an option per question: the **Grounded facts** toggle on the Ask and
  Test bench pages, `"grounded": true|false` in the API, `--grounded` / `--free-text` in
  the eval. Free text is the default. Both modes check figures and citations.
  The repeated-run comparison is in the [eval journal](EVAL_JOURNAL.md).
* **Figures:** every amount, percentage and date must appear in the evidence, a tool
  result or the question, under the same repair-then-remove rule.

The original Runs 13–15 reported no unsourced figure or unquoted claim in final answers. Run 11,
before the checks, shipped "turnover >€150M" (q01), and Run 13 a wrong SME rule (q16).
Quote-backing costs +76% output tokens and +4.7 s median latency; switch it off for speed.
**What it cannot catch:** a genuine quote applied outside its scope (Run 15: q02 lists an
exception as a prohibition, q05 omits that Art. 100 covers only Union institutions).

**Read the two quality rows together.** The rubric is keyword-based, so a human read of
every answer goes with it. Run 15's human read:
* **Partly correct:** q02 (one listed "prohibition" is an exception).
* **Wrong:**
  * q05 and q10: retrieval missed the deciding passage. q10 says the evidence does not
    cover it. The current rubric passes q10 on a keyword match, so it is too generous there.

Per-answer verdicts are in `eval/results/agent-quotes-2.human.json`. With 16 questions,
one run's ±1 is noise: Runs 11, 13 and 15 score 15, 14 and 15 on the current rubric, and 14, 13
and 13 on the human read. The failures have moved from invented statements to retrieval
gaps and misread context.

* **Single-shot RAG** has no scope check and no tools. In its first run it invented a
  10% fine rate. In `baseline-v2` it misses 3 of the 4 dates the Omnibus changed or
  added, and 2 of the 4 fine amounts it is asked for.
* **The agent's value** comes from decomposition plus deterministic tools. Run 7
  passes 8 of 9 fine or date questions and Run 15 passes all 9. Amendment
  linking puts the amending text next to the original.
* **The 18 questions are a development set** (every change was checked against them).
  The human read found the rubric too generous on q16 twice; rubric v3 now requires the
  prohibited-practice tier. See the journal.

**How we got there.** Fifteen runs over one day, each driven by a failure the previous
run exposed:
* JSON truncation and an under-described tool enum
* retrieval drift and citation-format false alarms
* an LLM grader that hurt more than it helped

An independent review (Codex `gpt-6.2-astra`) then showed that the first rubric had
rewarded two wrong fine rates and that one metric was broken. We fixed both, re-scored
every run, fixed the defects the review exposed (truncated evidence, incomplete
amendment linking, verifier gaps), and measured the fix. The first try made the verifier
over-strict (Run 8), and the corrected version became Run 9. Run 10 fixed a wasted
replan that turned up while writing the docs' worked example from a real trace. A second
review of the final state led to Run 11, code checks on every figure to Run 13, and
quote-backed claims to Run 15. The full timed record is in
[docs/EVAL_JOURNAL.md](EVAL_JOURNAL.md); the review and dispositions are in
[docs/REVIEW.md](REVIEW.md).

**Retrieval ablation (node level, raw questions, top 5):** dense recall 0.72 / MRR 0.52;
BM25 0.75 / 0.53; hybrid RRF 0.72 / **0.61**; hybrid + cross-encoder **0.78** / 0.58.

## End-to-end A/B: before and after the review work

Five runs per arm on rented GPUs (`docs/AB_PLAN.md`, journal "End-to-end A/B on rented
GPUs"). Fully correct, free text, mean of 5 interleaved rounds on five GPU types; the
planner-fix column is 3 runs on a single pod, so it is not measured the same way:

| set | before review (`ab-before`) | final, floor 1.0 | final, no floor | final + planner fix (3 runs, 1 pod) |
|---|---|---|---|---|
| held-out (of 48) | 35.8 | 37.4 | 38.4 | 39.0 |
| dev (of 16) | 16.0 | 14.8 | 14.8 | 15.7 |
| external benchmark (of 20) | 14.8 | 13.6 | 13.8 | 12.7 |

* On held-out the final system is ahead in every comparison, but no difference is
  significant at 5 runs (final − before on novel questions: +0.042, 95% CI
  [−0.053, +0.147]).
* Grounding got stricter: fewer invalid citations, and unquoted claims are removed.
* Accuracy on the novel held-out questions was the primary metric for choosing the
  reranker floor. Neither lower floor met the pre-set rule, so the floor stayed at 1.0.
* The A/B found a planner regression (a CV-screening tool treated as an Annex I product),
  caused by a review fix that removed a prompt example. A one-sentence rule fixes it on
  dev. Four questions that usually passed in the final arm (h35, x13, x16, x20)
  pass at most once in three runs with the fix. It gains on h05, h41, h52, x04 and x10.
  The journal gives the per-question results. The fix arm still needs the same five
  rounds as the others.
* The held-out "novel" comparison (n = 38) includes four out-of-scope refusal questions
  that every arm always passes, and the bootstrap resamples questions only, not rounds
  or GPU types; both make the intervals somewhat narrower than they should be.
* On the external benchmark no step 7 version beats the old system. Some external
  failures later informed the step 8 fixes.

## Limitations in full

* **Evaluation size and authorship:** the 16 in-scope development questions and the 52
  held-out questions were written by one person, the held-out set after development.
  The 20 external questions come verbatim from a published benchmark (arXiv 2603.09435,
  CC BY 4.0). Scores are keyword rubrics checked by human reads, not an LLM judge. Next:
  a second author for the held-out set, and human or LLM-judge scoring of claim support.
* **Plain-RAG baseline without amendment linking:** step 8 measured plain RAG on all
  three sets (see "Agent or plain RAG"). That baseline does not join amendments.
  Amendment linking is a deterministic join and could be added to plain RAG, which would
  narrow the gap on amendment questions. Next: an arm with plain RAG plus amendment
  linking.
* **External set no longer fully independent:** the step 8 fixes were derived from
  external failures (x10, x17), so later external scores are partly in-sample.
* **Answers that go out unverified:** on held-out questions, 18–27% of default-mode
  answers carry a "not verified" note and 3–9% fail the citation check
  (step 7 A/B).
* **The rerank floor drops some needed passages:** the passage-level eval shows that the
  reranker's score floor (1.0) removes gold passages more often than it removes noise.
  Lower floors (−2, and none) were tested in the end-to-end A/B: none was significantly
  better on held-out questions, so the floor stays at 1.0. Three reranker arms met the
  pre-registered replacement rule in the retrieval bake-off but were not adopted; the
  journal gives the reasons.
* **Context budget:** evidence is capped at about 7,700 characters for the 8k context.
  When a plan already fills it, completed provisions can push out lower-ranked
  passages (held-out h51 in the replay, with no rerank floor only).
* **Throughput:** requests queue at the model. See the load-test recommendations.
* **Law as code:** fine and date rules are hand-encoded and need review when the law
  changes. Next: generate the tool tables from the consolidated text, with tests.
* **No multi-turn memory or authentication.** The graph accepts a checkpointer for
  conversation state, but it is not wired in.
