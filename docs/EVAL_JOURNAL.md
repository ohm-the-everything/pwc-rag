# Evaluation journal: how the eval drove the design

Every change after the first working version was made because an evaluation run, or a
review of one, showed a specific failure. This journal records each run in order: when
it ran, what it measured, what we read from it, and what we changed next. It also
records where **the evaluation itself was wrong**. An independent review at 11:06
showed that the first rubric had rewarded two wrong answers, and the scores below were
corrected.

Times are CET on 8 December 2026 unless otherwise dated. The score tables use
the 12 December rescore, made before that evening's q10 repair, except where
explicitly labelled historical. The repair changes the dev scores of some single runs
(Run 15: 14 → 15 of 16); see "q10 rubric repaired". Human reads,
traces, timing and the decisions taken at the time are unchanged. Older runs predate
the shared context limit. Reconstructing their evidence can omit labels the writer
actually saw, so citation and figure flags on those runs measure replay agreement.

## Set-up and method

* **Hardware and model:** Apple M6 Mac mini (16 GB), Ollama 0.40.21 (MLX runner, 1
  slot), `qwen3.5:9b` (digest `d63f830f28d5`), thinking off, temperature 0. Embedded
  Qdrant. The as-of date is frozen to 2026-12-08. Questions run one at a time.
* **Questions:** `eval/questions.yaml`, 18 questions: 16 in scope (lookups,
  multi-part, fines, deadlines, Omnibus-specific, one with missing facts) and 2 out of
  scope. **They are a development set:** every change below was checked against them,
  so the scores measure progress on known questions, not generalisation.
* **Scoring (current rubric, `eval/run_eval.py`):**
  * **facts:** the share of required fact groups found in the answer *body*. The
    verifier's appended caveat is stripped, so a warning can't supply the required
    words. Amounts and dates are matched tolerantly but as whole tokens: `€60 million` =
    `EUR 60,000,000`, but `€160 million` ≠ `€60 million`.
  * **contradictions:** a fine cap that contradicts Art. 99/101 (e.g. "EUR 35m or 3%"),
    or a question-specific `forbidden` pattern (e.g. "no specific deadline" for q08).
  * **fully correct:** all facts present and no contradiction.
  * **tool selection and arguments:** read from the planner's own trace, counted per
    call (e.g. 9/10), not averaged per question.
  * **verifier:** acceptance of the *first* answer, kept apart from eventual acceptance
    after a revision.
* **Human check:** for the final run, every answer was also read and judged by hand,
  because a keyword rubric can't judge reasoning (see Run 9).
* **Raw results:** `eval/results/<run>.json` holds per-question answers and full node
  traces. `<run>.rescored.json` re-scores the same answers with the current rubric
  (`run_eval.py rescore`). Runs from Run 8 on also store a `meta` block: start/end
  time, git commit, model digest and settings.
* **Provenance of earlier times:** Runs 0–7 predate the `meta` block. Their times come
  from the session log (start) and the result files' modification times (end).

---

## Run 0: retrieval ablation (node level, no LLM)
**09:57** (original) and **11:20** (re-run like-for-like after the review) ·
`eval/results/retrieval.json` · `run_eval.py retrieval`

The raw question goes to each retriever, and we check whether the gold provisions
appear in the top 5. Every arm draws 20 candidates and is scored on its top 5. The
11:20 re-run fixed two flaws in the original comparison: the reranked arm had amendment
links added to its recall but not to its MRR, and only that arm got the links. Now
links are a separate row.

| retriever | recall@5 | MRR |
|---|---|---|
| dense (bge-small) | 0.72 | 0.52 |
| sparse (BM25) | 0.75 | 0.53 |
| hybrid (RRF; prefetches 2×20 per modality) | 0.72 | **0.61** |
| hybrid + cross-encoder rerank | **0.78** | 0.58 |
| hybrid + rerank + amendment links | 0.78 | 0.58 |

**Reading.**
* No single retriever wins. RRF most often puts a gold provision first (MRR), and the
  cross-encoder finds more of them in the top 5 (recall).
* On *raw* questions, amendment links add no recall at the provision level. Their value
  is in the answers: the evidence shows the amended rule next to the original one
  (Runs 1, 9).
* Recall@5 below 0.8 on raw questions is why the planner writes a focused query for each
  sub-question rather than searching with the user's text.

**Decision.** Keep hybrid → rerank → link.

---

## Run 1: first end-to-end agent run
**09:57–10:06** (8.2 min) · `agent-llm` · commit `7c8d242` (first working version)

| fully correct | facts | contradictions | evidence recall | verifier: first pass / eventual | crashes | LLM calls/q | p50 | max |
|---|---|---|---|---|---|---|---|---|
| 10/16 | 70% | 0 | 0.62 | 57% / 71% (of 14) | 2 | 5.8 | 19.9 s | 60.0 s |

(This run stored no node traces, so tool selection is not scored from the planner.)

**Failures, by cause:**
1. **2 crashes (q11, q16):** JSON was cut off at the 400-token output cap
   (`EOF while parsing`). Both crashes happened after the guard, but a crash lost the
   whole state, so the guard metric counted them as guard failures too.
2. **Wrong or missing deadline tool (q06, q08, q14):** the planner saw only bare enum
   names (`gpai_models_legacy`). It chose `high_risk_legacy_public_authorities` for an
   Annex I question, or no tool at all.
3. **Retrieval drift (q02, q05):** the planner appended "EU AI Act 2026 Digital Omnibus"
   to queries, so retrieval returned the Omnibus amendment to Art. 5 instead of Art. 5
   itself. On q05 it cited **Art. 100** (fines on EU institutions) as the rule for
   companies.
4. **Repair leaking (q06):** the repaired answer said "(Note: the claim … is unsupported)".

**Changes (10:06–10:07):**
* The structured output cap went from 400 to 1024 tokens. A malformed JSON reply gets
  one retry, then a safe fallback per node.
* The planner prompt describes each deadline category in one line, plus a map of key
  provisions (fines → Art. 99, GPAI fines → Art. 101, dates → Art. 113, transitional
  rules → Art. 111). It is told not to add years or "Omnibus" to queries.
* **Bidirectional amendment linking:** a retrieved Omnibus point also pulls in the
  provision it amends.
* The repair prompt forbids mentioning the fact check.

---

## Run 2: after the planner and robustness fixes
**10:07–10:15** (8.6 min) · `agent-v2`

| fully correct | facts | contradictions | evidence recall | verifier: first pass / eventual | crashes | LLM calls/q | p50 | max |
|---|---|---|---|---|---|---|---|---|
| 12/16 | 92% | 1 (q08) | 0.88 | **7/16** / 10/16 | 0 | 8.4 | 22.1 s | 66.8 s |

**Reading.** There were no crashes, and evidence recall rose from 0.62 to 0.88. But the
verifier rejected the first answer **9 times out of 16**, and each corrective loop cost
about 20 s and 3–5 LLM calls. Reading the six rejections examined at the time:
* 3 were **false alarms from citation format.** The model writes
  `[deadline_calculator, AI Act Article 99]` (two labels in one bracket) or `[AI Act
  Article 26(2)]` (a paragraph of a valid label). The exact-match check called these
  invalid.
* 1 flagged a **premise from the question** ("an SME with €40m turnover") as unsupported.
* 2 were real (the model contradicted the tool's date, or over-generalised).

The other three rejections were not analysed at the time (this run saved no traces). The
same rubric-v2 re-score also shows q08 *denying* that a deadline exists ("no specific
compliance deadline"). Rubric v1 had counted it correct because the date appeared
elsewhere in the text.

**Changes (10:15–10:16):**
* Citation parsing splits multi-label brackets and accepts paragraph-level refinements
  of a valid label (`citation_valid`), with a unit test.
* The verifier now sees the question and treats facts stated there as premises.
* Each eval row stores the full node trace.

---

## Run 3: after the verifier fixes
**10:16–10:23** (6.4 min) · `agent-v3`

| fully correct | facts | contradictions | evidence recall | tool calls: correct / args exact | verifier: first pass / eventual | LLM calls/q | p50 | max |
|---|---|---|---|---|---|---|---|---|
| 13/16 | 92% | 0 | 0.78 | 9/9 / 8/10 | **13/16** / 15/16 | 6.2 | 17.2 s | 65.9 s |

**Reading.** First-pass acceptance went from 7/16 to 13/16. LLM calls fell from 8.4 to
6.2 per question, and p50 from 22 to 17 s. The per-node trace of the slowest question
(q01, 66 s) showed where the time goes:

| step | output tokens | time |
|---|---|---|
| guard | 85 (mostly a free-text "reason") | 2.4 s |
| planner | 230 | 6.3 s |
| **re-planner** | **738** (every optional field written as `null`, plus a long rationale) | **22.0 s** |
| synthesizer | 298–386 | 9.7–10.4 s |
| grade × 4, rewrite × 1 | 11–26 each | 1.6–3.2 s each |

Prefill runs at about 1,000 tok/s (the largest prompt, 2,491 tokens, took 2.6 s), and
decode at about 35 tok/s. One output token therefore costs as much time as about 28
prompt tokens. **In this run, decode dominated:** the re-planner's 738 output tokens
alone took 22 s. Output tokens were the first lever. (Prompt size became the second
one after Run 9 put whole chunks into the evidence; see LOADTEST.md.)

**Calibration (10:23, `eval/calibrate_grading.py`).** Could the cross-encoder's score
replace the LLM grader? We paired 145 reranked passages with the LLM's grade. Even at
score ≥ 5, only 76% of passages are ones the LLM kept. The scores agree only loosely, so
the deciding test has to be end to end: which judge gives better *answers*?

---

## Run 4: ablation with LLM grading turned off
**10:31–10:39** (7.5 min) · `agent-grade-off` · same code as Run 3, `GRADE_MODE=off`

| fully correct | facts | contradictions | evidence recall | tool calls: correct / args exact | verifier: first pass / eventual | LLM calls/q | p50 | max |
|---|---|---|---|---|---|---|---|---|
| **15/16** | **100%** | 1 (q16) | 0.81 | 9/9 / 9/10 | 12/16 / 15/16 | **4.3** | 18.4 s | 63.1 s |

**Reading.** Answers got *better* without the LLM grader (13 → 15 fully correct, facts
92% → 100%), with 30% fewer LLM calls. On 16 questions that's not significant, but there
is no evidence that the grader earns its cost. The traces show how it hurts: it drops
passages that matter (q09 lost the "inform" sentence of Art. 50), and when it is strict
it triggers rewrite loops.

**Changes (10:39):**
* **`GRADE_MODE=reranker` (new default).** The grade node keeps passages with
  cross-encoder logit ≥ 1.0, plus the amendments of kept provisions. Below 2 relevant
  passages, the LLM rewrites the query once. The threshold comes from the calibration
  data: it keeps 86% of passages.
* **Token diet:** the planner emits a discriminated union (`SearchStep | FineStep |
  DeadlineStep`) instead of one flat object with null fields. The free-text guard
  "reason" and plan "rationale" were removed, since nothing downstream used them.
  (Setting `maxLength` in the JSON schema was tried first. Ollama's MLX runner does not
  enforce it; it truncates the JSON instead, and the call fails.)

---

## Run 5: "final" configuration (before the review)
**10:39–10:45** (5.2 min) · `agent-final` · reranker grading + token diet

| fully correct | facts | contradictions | evidence recall | tool calls: correct / args exact | verifier: first pass / eventual | invalid citations | LLM calls/q | output tok/q | p50 | max |
|---|---|---|---|---|---|---|---|---|---|---|
| 13/16 (v1 rubric said 15/16) | 100% | **3 (q05, q10, q16)** | 0.94 | 9/10 / 9/10 | 11/16 / 13/16 | **1/16 (q06)** | 4.7 | **406** (Run 1: 641) | **14.3 s** | **40.9 s** |

At 10:45 we reported this as "94% fully correct, 0% invalid citations". The review
showed both were wrong (see below).

## Runs 6 and 7: controls
**10:45–10:47** `baseline` · **10:47–10:52** `agent-final-llmgrade`

The same 18 questions against two controls:
* **Single-shot RAG** (`baseline`): the same retriever, reranker, synthesis prompt and
  model, but no guard, planner, tools or verifier.
* **The Run 5 agent with `GRADE_MODE=llm`** (`agent-final-llmgrade`).

| | single-shot RAG | agent, LLM grading | agent, Run 5 |
|---|---|---|---|
| fully correct | 6/16 | 12/16 | 13/16 |
| facts covered | 59% | 91% | 100% |
| contradictions | 2 (q03: "10%" rate; q08) | 2 | 3 |
| out-of-scope refused | 0/2 | 2/2 | 2/2 |
| LLM calls / question | 1.0 | 6.2 | 4.7 |
| latency p50 / max | 7.0 / 13.4 s | 15.0 / 45.4 s | 14.3 / 40.9 s |

**Reading.**
* Single-shot RAG fails mostly where the agent has tools:
  * On q03 it *invented* a 10% rate and gave €35M instead of €2.8M.
  * On q04 it found no amount at all.
  * It missed the Omnibus dates: q06 has no Annex I date, and q14 gives the general
    2 Aug 2026 date instead of 2 Dec 2026.
  * Its one fine success is q15, the GPAI cap, where Art. 101 was in its top 5.
* LLM grading confirms Run 4 on the newer code: 1.5 more LLM calls per question, and
  one fewer fully correct answer.

---

## Independent review (11:06–11:10) and fixes (11:10–11:19)

Codex (`gpt-6.2-astra`, read-only) reviewed the code, the docs and the raw result files
against the brief. Its findings and what we did about each are in
[REVIEW.md](REVIEW.md). Those that changed this journal:

1. **The rubric rewarded a wrong legal statement.** The Run 5 q16 answer says the
   prohibited-practice cap is "€35m or **3%**" (the law says 7%). It got full credit
   because it contained "turnover" and "infringement". q05 had the same error.
   → Rubric v2: contradiction checks on statutory fine pairs, and per-question
   `forbidden` patterns.
2. **"0% invalid citations" was a measurement bug.** The verifier computed invalid
   citations but never stored them, so the evaluator always read an empty list. Run 5
   actually had 1/16 (q06).
3. **"Verifier accept 62% → 94%" mixed two metrics.** It was eventual acceptance,
   excluding rows without a verdict. The first-pass figures are 7/16 → 13/16 (Runs 2 →
   3) and 11/16 (Run 5).
4. **"Tool arguments exact" compared outputs, not arguments.** A wrong turnover that
   produced the same cap would pass. Now arguments are compared with the planner's own
   output, per call.
5. **Real defects behind the q04 caveat:**
   * Evidence was cut at 1,100 characters, removing the Omnibus Art. 99(6a) text.
   * Amendment linking took only the first chunk of each amendment point.
   * Reverse-linked base provisions were dropped by the reranker grader.

   So the verifier judged a *correct* SMC answer against the unamended Art. 99(4) and
   told the user it was wrong.
6. **Duplicate chunk IDs:** Annex VIII restarts its numbering in each section, so
   distinct passages shared one ID and one citation.

**Changes (11:10–11:19):**
* **Evidence:** whole chunks, and all chunks of a linked amendment point retrieved
  (the synthesizer still gets at most 4 linked passages per search).
* **Linking:** base provisions that a kept amendment changes are now kept.
* **Chunk IDs:** annex IDs include the section (`Annex VIII Sec. B(1)`).
* **Verifier:**
  * code checks for fine-cap pairs
  * paragraph-level citations checked against the passage text
  * amounts and dates matched as whole tokens
  * a missing-evidence or unsupported-claim flag blocks acceptance even when the model
    also says "grounded"
* **Tools:** the deadline tool separates application dates from compliance deadlines
  and states the Art. 6(5) and Art. 101 exceptions.
* **Planner:** a turnover the question doesn't state is no longer used.

---

## Run 8: review fixes, first try (regression)
**11:20–11:27** (7.4 min) · `agent-review-fixes` · commit `0940606+dirty`

| fully correct | facts | contradictions | verifier: first pass / eventual / give-up | LLM calls/q | output tok/q | p50 | max |
|---|---|---|---|---|---|---|---|
| 15/16 | 97% | 0 | **1/16** / 1/16 / **15/16** | 6.6 | 621 | **27.0 s** | 50.7 s |

**Reading.** Content improved: no contradictions, and q02 now names social scoring. But
**the stricter verifier rejected almost everything**: 15 of 16 answers went
replan → give-up and were returned with a "not verified" caveat. p50 latency nearly
doubled. The trace showed two causes:
* The model fills the optional `missing_evidence` field with "None", "none", "0" or
  "[]" instead of leaving it empty. The new rule treated any non-empty value as missing
  evidence and forced a replan.
* The new cap-pair check read "€40m turnover … 7%" (q03) and "€10bn … 3%" (q15) as
  fine caps.

**Changes (11:29):**
* None-like strings are normalised to empty.
* Only amounts the evidence states as caps are compared.
* Two regression tests.

## Run 9: review fixes, corrected
**11:30–11:35** (5.3 min) · `agent-review-fixes-2` · model `d63f830f28d5`

| fully correct | facts | contradictions | evidence recall | tool calls: correct / args exact | verifier: first pass / eventual / give-up | invalid citations | LLM calls/q | output tok/q | p50 | max |
|---|---|---|---|---|---|---|---|---|---|---|
| **15/16** | **97%** | **0** | 0.75 | 9/9 / 9/10 | 10/16 / 14/16 / 2/16 | **0** | 4.8 | 456 | **13.7 s** | 59.6 s |

**Human check of all 16 answers:** 14/16 correct.

| question | rubric | human | note |
|---|---|---|---|
| q01–q03, q06–q15 | ✓ | ✓ | |
| q04 (SMC fine) | ✓ | ✓, with a **false caveat** | The answer (€15M, "whichever is lower" via Art. 99(6a)) is right. The verifier's give-up note wrongly questions whether an SMC is an SME. |
| q05 (SMC relief and Art. 5) | ✗ | ✗ | The conclusion ("No") is right, but the reasoning claims the evidence holds no SMC rule. Retrieval missed Omnibus point 38 for the planner's query. |
| q16 (no facts given) | ✓ | **✗** | It attributes the €35m / 7% tier to Art. 26(11) obligations. The verifier noticed ("the evidence does not state a maximum fine of EUR 35,000,000 or 7% for Article 26(11)"), but in its missing-evidence field rather than as an unsupported claim. So it replanned instead of repairing, then gave up, and the answer went out with a caveat but wrong content. The rubric can't see a misattributed tier. |

**Reading.**
* Against Run 5:
  * contradiction flags fell from 3 to 0, and invalid citations from 1 to 0
  * p50 latency held (13.7 s vs 14.3 s)
  * output tokens rose 12%, because whole chunks give the synthesizer more to say
* **Evidence recall fell from 0.94 to 0.75**, which the traces explain:
  * In q06 the planner chose only the deadline tool and no search. The answer is
    correct, but no Art. 6 passage was shown.
  * In q05 and q14 the planned queries missed the gold provision.
  * In q14, after the planner re-proposed the same work, the fallback searched with the
    verifier's complaint text, which is not a good query.

  This is planner variance on single questions, and it shows up in the score because
  the set is small.
* The baseline was re-run on the same code (`baseline-v2`, 11:27–11:30). It reached
  9/16 with whole-chunk evidence. It still refuses 0/2 out-of-scope
  questions. On the nine questions with expected calculator calls,
  it gets 4/9 fully correct against the agent's 9/9.

## Load test (11:37–13:58)
Not an eval run, but it used the Run 9 code: 350 requests in 4 runs, 0 errors. The
results, and how they confirm the latency lessons below, are in
[LOADTEST.md](LOADTEST.md).

## A bug found while writing the docs (15:00)
The user-facing docs got a worked example generated from a real trace (Run 9, q01). That
trace showed a wasted round:
* The verifier answered `missing_evidence: "None. All claims regarding … are supported
  by the provided evidence."`.
* The normaliser from Run 8 only caught a bare "None", so this counted as missing
  evidence. The verifier replanned, and the replan searched for that sentence.
* The answer was right both times; the detour cost about 23 s and 4 LLM calls.

**Fix (15:02):** a "None" followed by an explanation (`None.`, `N/A -`, `No missing
evidence.`) now counts as empty, but "None of the evidence states X" still counts as a
finding. Regression tests cover both kinds.

## Run 10: verifier "None. …" fix
**15:05–15:10** (4.7 min) · `agent-none-fix` · model `d63f830f28d5`

| fully correct | facts | contradictions | evidence recall | tool calls: correct / args exact | verifier: first pass / eventual / give-up | invalid citations | LLM calls/q | output tok/q | p50 | max |
|---|---|---|---|---|---|---|---|---|---|---|
| **14/16** | 97% | **1** | 0.75 | 9/10 / 9/10 | **12/16** / 15/16 / 1/16 | **0** | **4.3** | 408 | 13.4 s | 58.4 s |

**Reading.**
* The verifier accepted the first answer in 12 of 16 cases (Run 9: 10). The two
  wasted replans (q01, q14) are gone, so LLM calls fell from 4.8 to 4.3 per question
  and output tokens fell 10%. The 12 December rubric flags the negative wording
  of the q10 exception. It scores 14/16 overall and 9/9 on fine and date questions.
* The q04 false caveat is gone: the answer (€15M for an SMC, the lower of the two caps)
  is now accepted after one repair.
* The one extra tool call (q09) is a harmless deadline lookup for the transparency
  rules next to the search.
* The evidence recall misses are the same planner-variance cases as in Run 9:
  * q03 and q06: tool only, no search
  * q05 and q14: the query missed the gold provision

**Human read of the answers that changed or were flagged:**
* **q04: correct.**
* **q05: still wrong.** The conclusion is right, but the reasoning says the evidence has
  no SMC rule; same retrieval miss.
* **q16: still wrong.** It applies the €35m / 7% tier to Art. 26(11) duties, which
  passes the rubric.

So the human count stays at **14/16**.

**A rubric fix that was tried and dropped (15:10–15:12):** a `forbidden` regex for q16
(35m near "Article 26"/"operator obligations"). Tested on every saved run, it missed
the Run 9 answer, it matched Run 10 only by accident, and it would flag a correct
answer that lists both tiers in one sentence. A keyword rubric cannot check which tier
belongs to which provision. That stays with the human read, and it is listed below as a
deterministic check to build.

## Second independent review (15:13–15:18) and fixes (15:18–15:24)
The same reviewer (Codex `gpt-6.2-astra`, read-only) checked the final state: code,
docs, raw eval and load-test files, and the new UI and docs site. It confirmed the
original scores (15/16 in Runs 9 and 10 under rubric v2) and the four load-test
tables. It found 7 must-fix and 9 should-fix items. The ones that touch the
evaluation:

1. **Two evaluation questions had been deleted, by us.** A regex edit meant to remove
   the dropped q16 rule (15:11) also removed q17 and q18 (the out-of-scope traps). Run 10
   was not affected (it ran before the edit), but a new run would have had no refusal
   trials, and re-scoring failed. The file was restored from git. Re-scoring now checks
   that every saved question id exists in the gold set.
2. **Scenario gold answers missing a premise.** Three Test bench scenarios expected an
   answer that depends on a fact the question did not give:
   * "incorrect information **in reply to a request**" (Art. 99(5))
   * a **third-party conformity assessment** for the Annex I date
   * the **company size** for "whichever is higher"

   The questions now state these premises.
3. **The fine tool could take the wrong number.** "A €15m fine at €2bn turnover" was
   read as €15m turnover, and `turnover_stated` matched the "2" in "Article 2". The
   turnover is now the amount tied to turnover wording; an ambiguous question gives none,
   and only whole amounts match. When the question gives no company size, the tool still
   assumes a large undertaking but says so, and gives the SME cap too (the size can
   reverse the rule).
4. **The "None. …" fix was too broad.** "None. However X is not supported." would have
   been cleared. Now any hedge or negation after the "None" keeps the text.
5. **Truncated answers.** Run 10's q16 answer stopped mid-sentence at the 700-token cap.
   The stop reason is now recorded per call; a cut-off answer is trimmed to its last
   complete sentence and says so.
6. **Citation checks in re-scores were label-level.** Saved runs kept only labels, not the
   evidence text, so a wrong paragraph number passed. Runs now save the evidence text,
   and re-scores record which level they checked (`citation_check`). Runs 1–10 are
   label-level, Run 11 paragraph-level.
7. **Claims narrowed:**
   * "answers contradicting the law" is now "contradictions found by the rubric"
   * Little's law is a consistency check, not proof of the bottleneck
   * the two-slot mechanism is a hypothesis
   * the amendment-linking guarantee has a budget

The other findings (a request-scoped configuration revision, strict config validation,
index rebuilds that could delete the live index, Test bench pass rules) are code fixes;
see [REVIEW.md](REVIEW.md) §4.

## Run 11: after the second review
**15:24–15:29** (4.7 min) · `agent-review2-fixes` · model `d63f830f28d5`

| fully correct | facts | contradictions | evidence recall | tool calls: correct / args exact | verifier: first pass / eventual / give-up | invalid citations | LLM calls/q | output tok/q | p50 | max |
|---|---|---|---|---|---|---|---|---|---|---|
| **15/16** | **98%** | **0** | **0.81** | 9/10 / 9/10 | 10/16 / 15/16 / 1/16 | 1/16 (paragraph-level) | 4.7 | 395 | 13.6 s | **31.7 s** |

**Human read of all 16 answers** (saved per answer in
`eval/results/agent-review2-fixes.human.json`): **14 correct, 1 partly, 1 wrong.**
* **q05 is now correct.** Retrieval found Omnibus point 38, and the answer explains
  that Art. 99(6a) covers paragraphs 4 and 5 only. It was wrong in Runs 9 and 10.
* **q01 is partly correct.** The figures are right, and the new size assumption works
  (€60m large, €15m SME). But the writer invented an SME threshold ("turnover >€150M"),
  and the verifier accepted it.
* **q16 is wrong in a new way.** It no longer misattributes the 35m tier, but it
  presents €15m / 3% as "the maximum fine" and leaves out the prohibited-practice tier.
  The original v2 rubric passed it. The current rubric fails it. The paragraph-level check
  caught four invented citation formats ("Article 99 paragraph 4"), and the verifier
  gave up with a caveat.

**Reading.**
* **Run-to-run variance is the honest frame.** Rubric 14 → 15 and human 14 → 14 (with
  different questions failing) are within the noise of one run of 16 questions at
  temperature 0 on a changing code path.
* **What clearly changed:** the max latency fell from 58 s to 32 s (q16 no longer
  replans twice). The verifier's first-pass acceptance dropped to 10/16, because two
  answers now get a repair first.
* **Invalid citations 1/16 is not a regression.** It is the first run checked at
  paragraph level.

## Grounded figures (15:45–16:20)
**Question asked (15:45):** how do we stop the system stating false information? The
human read of Run 11 showed two failures the checks could not see: q01 invented an
SME threshold ("turnover >€150M"; its citation was valid, the figure was in no source),
and q16 called €15m/3% "the maximum fine". Four options were weighed:
1. a code check on every figure
2. quote-backed claims
3. fine tiers handled by code
4. removing unproven claims instead of flagging them

1 and 3 were built first, because they are cheap and aim at the failures actually seen.

**What was built (15:50–16:05):**
* **Figure check** (`aiact.grounding`): every euro amount, percentage and date in the
  answer must be found in the evidence, a tool result or the question. It allows 0.5%
  for rounding and does not treat article numbers or years as figures. A failure is a
  verifier problem, so the writer gets one repair round. If the figure is still there,
  the sentence is removed with a note, unless it also carries a calculator figure, in
  which case it stays and is listed in the caveat.
* **Tier attribution:** a sentence with one statutory cap pair whose provisions all
  belong to another tier is flagged. A contrasting sentence ("excluding Article 5") is
  skipped.
* **Tier overview:** a fine question without the breach, the size or the turnover now
  gets every tier from the fine tool, and the writer is told to list them and ask for
  the facts.
* **Calibrated before use on saved answers:**
  * Figure check on Run 11's 16 answers (the only run with evidence text saved): it
    flags exactly q01's €150M.
  * Tier check on all 216 saved answers: a first version flagged a correct sentence
    ("excluding those under Article 5"). After adding exclusion words, it flags only the
    real error, `agent-v3` q16 (€35m/7% for Articles 16 and 101).
  * It does **not** catch the Run 9/10 q16 error: that error cites the right paragraph
    (99(3)) and describes it wrongly. A code check cannot see that.
* **Rubric v3:** q16 must state the €35m tier, and the tier overview is its expected
  tool call. Re-scored, Run 11 falls from 16/16 to 15/16 (q16), matching the human read.
  Run 10's q16 still passes, because it mentions €35m while misdescribing it.

**Run 12 (16:07–16:12, `agent-grounding-crashed`): crashed on 2 questions.** The
verifier's older tool-figure check read `max_fine_eur`, which the tier overview does not
have (q04, q16). Fixed, with a regression test. The run still showed the check working:
* q01's first draft invented "EUR 100,000,000"; the check caught it.
* q05's first draft invented "€30m / 6%"; also caught, both fixed in the repair round.

## Run 13: grounded figures
**16:12–16:17** · `agent-grounding` · 12 December rubric

| fully correct (12 December rubric) | facts | answers with an unsourced figure | tier misattributions | evidence recall | tool calls: correct / args exact | verifier first pass / give-up | invalid citations | LLM calls/q | p50 | max |
|---|---|---|---|---|---|---|---|---|---|---|
| 14/16 | 94% | **0/16** (Run 11: 1/16) | **0** | 0.69 | 10/12 / 10/10 | 13/16 / 1/16 | 2/16 | 4.2 | 14.0 s | 37.9 s |

**Human read** (`agent-grounding.human.json`): **13 correct, 2 partly, 1 wrong.**
* **What improved:**
  * No final answer states a figure without a source. Two invented figures (q01, q05)
    were caught and fixed before the user saw them.
  * q16 is no longer wrong: it lists all four tiers exactly and asks for the breach,
    the size and the turnover.
* **What failed:**
  * q05 and q10 failed for retrieval reasons. For the same prompt, the planner chose
    different search queries than in Run 11 (q10 searched "employment recruitment" for
    credit scoring). This is the planner's run-to-run variance, not the new checks; it
    is the same q05 miss as in Runs 9–10.
  * q16 still has a legal error with no figure in it: it limits the SME reduction to
    the 99(4)/(5) tiers, while Art. 99(6) covers prohibited practices too. The tool's
    wording was ambiguous and was clarified (16:18). A re-run of q16 alone then stated
    the opposite error outright ("SMEs do not receive a reduction for prohibited
    practices"), against the tool text, so better wording alone does not fix it.

**Reading.**
* **Figures are now grounded by code.** That held in all 16 answers and was tested on
  the earlier failures.
* **Statements without figures are not**, and the model can still contradict a tool's
  prose. The next step is option 2, quote-backed claims: each claim must carry a
  verbatim quote that code finds in the cited passage.
* **The planner's search queries vary between runs** and drive the remaining retrieval
  misses. Searching with the user's question as well as the planner's query is the
  cheap fix to try next.
* **Within the noise of one run of 16 questions:** 14/16 on the 12 December rubric and 13/16
  on the human read, against 15 and 14 for Run 11 on the same rubric. The failures are
  different, retrieval rather than invention.

## Quote-backed claims (16:20–16:50)
**Why:** Run 13 left one kind of false statement that no code check could see: a legal
rule without a figure (q16, the scope of the SME reduction).

**What was built (16:20–16:26).** With `QUOTE_CLAIMS` on (the default), the writer
returns structured claims. Each claim names its **source**, copies a **quote** from it,
then states the claim. The source and quote come first, so the statement is written
from text the model has already picked.
* **Quote check (code):** the quote must be in the cited passage word for word, ignoring
  case, punctuation and plural endings, with "..." for elisions. A first version
  allowed 85% overlap; it was dropped before use, because one changed word can reverse
  a rule ("whichever is lower/higher") and still pass.
* **Fact-checker (LLM):** sees each claim next to its quote.
* **Failed quote:** one repair round, then the claim is removed with a note.
* **Fallback:** malformed output falls back to the free-text writer.
* **UI:** answer details show each claim with its quote and check.

**Run 14 (16:26–16:33, `agent-quotes`): 13/16, and 4 answers gave up.** The model
quoted well (67 of 69 quotes found in first drafts). The give-ups came from two
integration faults:
1. **My verifier prompt change backfired.** "Start each flagged claim with its number"
   made the verifier file numbered flags (and once the literal word "flagged_claims")
   under *missing evidence*. That triggered needless replans and then give-ups (q03,
   q04, q16).
2. **Gaps filed as claims.** The writer filed "the evidence does not say X" as a claim
   with the source "not_covered", which failed as an invalid citation. In q16 this
   removed exactly the sentence asking for the missing facts.

**Fixes (16:33):**
* The prompt now says that flags go in the unsupported-claims field.
* Code moves a numbered flag out of *missing evidence*.
* A claim without a real source becomes a "Not covered by the sources" line.
* Tests for both.

## Run 15: quote-backed claims
**16:34–16:40** · `agent-quotes-2` · 12 December rubric

| fully correct (12 December rubric) | facts | quotes found (first drafts) | claims removed | unsourced figures | caveats / give-ups | invalid citations | evidence recall | LLM calls/q | output tok/q | p50 | max |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **14/16** | 97% | **68/71** | 0 | **1/16** | **0 / 0** | **2/16** | 0.69 | 4.1 | 696 (+76%) | 18.7 s (+4.7) | 56.8 s |

**Human read** (`agent-quotes-2.human.json`): **13 correct, 1 partly, 2 wrong.**
* **What improved:**
  * q16 is correct: the SME rule is now stated rightly, backed by its quote.
  * No answer needed a caveat. The replay misses the original amendment labels on
    q08 and q16, generating two citation flags and one date flag on q08.
  * Each statement can be checked by the user against its quote in the UI.
* **What failed:** two errors are new in kind. **Genuine quotes read out of context:**
  * q02 lists a real-time biometric identification *exception* as a prohibited
    practice.
  * q05 gives the Art. 100 cap without saying that it covers only Union institutions.
* **Retrieval misses** (q05, q10) continue. q10 now states the gap ("the evidence does
  not cover creditworthiness") instead of a false "not high-risk", but it is still not
  an answer. The 12 December rubric flags the negative high-risk wording on q10; since
  that evening's repair the rubric passes q10 (15/16, no contradiction), which is too
  generous: the human read stays "wrong".

**Reading.**
* **Invention is now controlled for both figures and statements:** every claim rests on
  text that exists in the source.
* **What remains:**
  * **Retrieval:** the right passage was not found; next, also search with the user's
    question.
  * **Context:** a real quote applied outside its scope; next, give the checker the
    quote's surrounding sentence, or forbid quotes from exception lists.
* **Human-read correctness stayed at 13/16** (Run 13: 13 + 2 partly). The failures
  moved from wrong statements to retrieval gaps and misread context, and more of the
  errors are visible: the quote shows what the claim rests on.
* **The cost is real:** +76% output tokens and +4.7 s median. With one Ollama slot, that
  lowers throughput under load by about the same share; this was not re-measured with
  a load test.
* **`QUOTE_CLAIMS` stays on by default** for a compliance tool. It can be switched off
  in the Configuration page or the environment for speed.

---

## Repeated runs on a rented GPU (2026-12-09, 10:05–10:31)

**Why.** Every comparison so far rested on one run of 16 questions, where one question
is 6 points. We rented one RTX 4090 on RunPod (USD 0.89/h, budget cap USD 15 enforced by
a watchdog script, now `scripts/runpod.sh watchdog`; actual spend **USD 0.25**) and ran 15 full evals there.

**Setup.** Same code and prompts; the LLM URL pointed at the pod (`OLLAMA_BASE_URL`);
retrieval and reranking stayed on the Mac mini. New `--concurrency 8` runs 8 questions
at once, and a warm-up call keeps the pod's ~100 s model load out of the timings.
* **Not the same model build as the mini.** Ollama serves `qwen3.5:9b` as MLX NVFP4 on
  Apple silicon and as GGUF Q4_K_M on NVIDIA, so pod and mini results are not directly
  comparable. Comparisons below are pod against pod; the hardware is in each file's
  `meta.hardware`.
* **Speed.** One request: 125 output tokens/s on the pod against 31 on the mini; 8 at
  once: about 390 tokens/s in total. A full eval took about 1 min (5–6 on the mini).

**A mistake on the way (10:16).** The first batch was meant to alternate grounded and
free-text runs, but zsh passed "mode run-number" as one argument, so the eval never got
the mode flag and all nine runs used the default (grounded). Each result records the
mode it ran with (`meta.grounded`, `claims_mode_rate`), which is how it was caught; the
nine runs were renamed grounded r2–r10 and the free-text runs redone with a check.

**Results: 10 grounded runs, 5 free-text runs** (`eval/aggregate_runs.py`, mean ± SD
[min–max]):

| metric | grounded (n=10) | free-text (n=5) |
|---|---|---|
| fully correct (of 16) | 14.3 ± 0.5 [14.0–15.0] | 15.4 ± 0.5 [15.0–16.0] |
| facts coverage | 0.948 ± 0.015 [0.938–0.969] | 0.983 ± 0.016 [0.969–1.000] |
| contradictions | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| invalid citations | 0.031 ± 0.033 [0.000–0.062] | 0.050 ± 0.028 [0.000–0.062] |
| answers with unsourced figures | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| verifier give-ups | 0.050 ± 0.049 [0.000–0.125] | 0.037 ± 0.034 [0.000–0.062] |
| answers with removed claims | 0.20 ± 0.42 [0.00–1.00] | 0.00 ± 0.00 [0.00–0.00] |
| p50 latency s (8 at once) | 25.6 ± 1.6 [24.0–29.3] | 17.3 ± 0.7 [16.4–18.2] |
| output tokens / question | 666 ± 41 [613–726] | 422 ± 11 [413–440] |
| LLM calls / question | 3.96 ± 0.11 [3.83–4.11] | 4.16 ± 0.11 [4.06–4.33] |

Fully correct, per question (runs passed / runs):

| question | grounded | free-text |
|---|---|---|
| q01 | 9/10 ⚠ | 4/5 ⚠ |
| q02 | 10/10 | 5/5 |
| q03 | 10/10 | 5/5 |
| q04 | 10/10 | 5/5 |
| q05 | 4/10 ⚠ | 3/5 ⚠ |
| q06 | 10/10 | 5/5 |
| q07 | 10/10 | 5/5 |
| q08 | 10/10 | 5/5 |
| q09 | 10/10 | 5/5 |
| q10 | 10/10 | 5/5 |
| q11 | 10/10 | 5/5 |
| q12 | 10/10 | 5/5 |
| q13 | 0/10 ⚠ | 5/5 |
| q14 | 10/10 | 5/5 |
| q15 | 10/10 | 5/5 |
| q16 | 10/10 | 5/5 |
| q17 | 10/10 | 5/5 |
| q18 | 10/10 | 5/5 |


**What this shows.**
* **The spread is small.** Both modes vary by about half a question between repeats. The
  14 → 15 → 13 moves between single runs earlier in this journal were mostly noise.
* **On this model build, quote-backed claims cost accuracy:** 14.3 against 15.4 of 16,
  far outside the spread. The losses are systematic, not noise:
  * **q13 fails 10/10.** The quote is the full, correct Art. 27(1) sentence, but the
    claim written from it says *every* deployer must do the assessment, dropping "bodies
    governed by public law, private entities providing public services, Annex III 5(b)/(c)".
    The code checks that the quote exists, not that the claim keeps its qualifiers, and
    the LLM verifier accepted it every time. The free-text writer, given the same
    evidence, names the right deployers in 5/5.
  * **q02 passes 10/10** with the revised three-example rubric. The original rubric
    failed eight answers. Some claims still list an exception as a prohibition.
* **Evidence replay** flags citations in 3.1% of grounded and 5.0% of free-text
  answers. Neither mode has unsourced figures.
* **Cost:** grounded answers use 58% more output tokens and are 48% slower at p50.

**Decision pending.** Grounded facts stays available as a per-question option (Ask and
Test bench toggle, API `grounded`). Whether it should remain the default is open: on
this build it is less accurate. These results do not yet cover the mini's MLX build,
where Run 15 (one run) scored 14/16 grounded (12 December rubric).

## Free text becomes the default; condition checks for grounded facts (10:35–11:25)

**Decision (user, 10:35).** Free text is the default (`QUOTE_CLAIMS=false`); grounded facts
stays a per-question option, and gets a fix for the two systematic failures above.

**What was built.** Two code checks in `aiact.grounding`, run on every claim whose quote
was found:
* **Dropped condition** (`dropped_conditions`): if the quote carries a condition ("that
  are …", "except …", "unless …", "only where …"), at least a third of that condition's
  content words must be in the claim (q13).
* **Exception context** (`exception_context`): find the quote in the *whole* article
  (`Store.article_text`, chunks joined in order, because Art. 5(1)(h)'s lead-in is in the
  chunk before item (iii)); if the list's lead-in says "unless/except/shall not apply", the
  claim must call it an exception (q02).
* A flag triggers one repair; at give-up a too-broad claim is kept with the law's words
  next to it, an exception stated as a rule is removed. The writer and verifier prompts
  ask for the same.
* **False-alarm test before use** (as for the figure check): run over all 837 saved
  claims. First version: word forms ("verified"/"verify"), "exceptionally", and the Art.
  113 date list ("with the exception of Article 6(5), shall apply from:") gave false
  alarms; fixed (5-letter word prefixes, whole-word "exception", carve-outs followed by
  "shall apply" ignored). After that the exception check flagged only the 12 real q02
  misreadings. One mistake of mine: `get_store` was not imported, and a broad `except`
  hid it; the check then silently used the chunk. Found by testing the real index, fixed,
  and the fallback now logs.

**Pod trouble (10:40–10:47).** No secure RTX 4090 was free; a community 4090 came up but
Ollama ran the model on CPU (`size_vram: 0`), and the first eval crawled. Stopped,
terminated, redeployed on a secure 4090. `scripts/runpod.sh ready` now refuses a pod
whose model is not in GPU memory (the `runpod-eval` skill records all such pitfalls).

**Results: 10 grounded + 5 free-text runs with the fix** (same pod build, digest
56671c2ab938; RunPod spend for the whole day USD 0.67):

| metric | before-fix grounded (n=10) | fixed grounded (n=10) | free-text (new verifier) (n=5) | free-text (before) (n=5) |
|---|---|---|---|---|
| fully correct (of 16) | 14.3 ± 0.5 [14.0–15.0] | 15.4 ± 0.7 [14.0–16.0] | 15.6 ± 0.5 [15.0–16.0] | 15.4 ± 0.5 [15.0–16.0] |
| facts coverage | 0.948 ± 0.015 [0.938–0.969] | 0.982 ± 0.020 [0.948–1.000] | 0.983 ± 0.027 [0.938–1.000] | 0.983 ± 0.016 [0.969–1.000] |
| contradictions | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| invalid citations | 0.031 ± 0.033 [0.000–0.062] | 0.056 ± 0.035 [0.000–0.125] | 0.075 ± 0.028 [0.062–0.125] | 0.050 ± 0.028 [0.000–0.062] |
| answers with unsourced figures | 0.000 ± 0.000 [0.000–0.000] | 0.019 ± 0.030 [0.000–0.062] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| verifier give-ups | 0.050 ± 0.049 [0.000–0.125] | 0.075 ± 0.040 [0.000–0.125] | 0.075 ± 0.052 [0.000–0.125] | 0.037 ± 0.034 [0.000–0.062] |
| answers with removed claims | 0.20 ± 0.42 [0.00–1.00] | 1.00 ± 0.67 [0.00–2.00] | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] |
| p50 latency s (8 at once) | 25.6 ± 1.6 [24.0–29.3] | 29.4 ± 7.5 [22.4–48.6] | 20.1 ± 1.2 [19.0–21.7] | 17.3 ± 0.7 [16.4–18.2] |
| output tokens / question | 666 ± 41 [613–726] | 853 ± 95 [697–991] | 417 ± 34 [381–463] | 422 ± 11 [413–440] |
| LLM calls / question | 3.96 ± 0.11 [3.83–4.11] | 4.20 ± 0.17 [3.94–4.44] | 4.12 ± 0.13 [3.94–4.28] | 4.16 ± 0.11 [4.06–4.33] |

Fully correct, per question (runs passed / runs):

| question | before-fix grounded | fixed grounded | free-text (new verifier) | free-text (before) |
|---|---|---|---|---|
| q01 | 9/10 ⚠ | 9/10 ⚠ | 4/5 ⚠ | 4/5 ⚠ |
| q02 | 10/10 | 10/10 | 5/5 | 5/5 |
| q03 | 10/10 | 10/10 | 4/5 ⚠ | 5/5 |
| q04 | 10/10 | 10/10 | 5/5 | 5/5 |
| q05 | 4/10 ⚠ | 5/10 ⚠ | 5/5 | 3/5 ⚠ |
| q06 | 10/10 | 10/10 | 5/5 | 5/5 |
| q07 | 10/10 | 10/10 | 5/5 | 5/5 |
| q08 | 10/10 | 10/10 | 5/5 | 5/5 |
| q09 | 10/10 | 10/10 | 5/5 | 5/5 |
| q10 | 10/10 | 10/10 | 5/5 | 5/5 |
| q11 | 10/10 | 10/10 | 5/5 | 5/5 |
| q12 | 10/10 | 10/10 | 5/5 | 5/5 |
| q13 | 0/10 ⚠ | 10/10 | 5/5 | 5/5 |
| q14 | 10/10 | 10/10 | 5/5 | 5/5 |
| q15 | 10/10 | 10/10 | 5/5 | 5/5 |
| q16 | 10/10 | 10/10 | 5/5 | 5/5 |
| q17 | 10/10 | 10/10 | 5/5 | 5/5 |
| q18 | 10/10 | 10/10 | 5/5 | 5/5 |


**What this shows, read answer by answer, not just by the rubric:**
* **Rubric:** grounded 14.3 → **15.4 ± 0.7**, level with free text (15.6 ± 0.5).
* **q13 10/10, but not by the new check.** In all 10 runs the claims output hit the
  1,024-token cap for structured output (`stop_reason: length`) and the writer fell back
  to free text, which answers q13 correctly. Asking claims to keep their conditions makes
  them longer, and Art. 27's quotes are long. The fallback did its job; the check itself
  was not tested on q13 in these runs.
* **q02 10/10 by the rubric, about 3/10 fully right by reading.** Social scoring is now
  listed, but 7 of 10 answers still list "localising suspects" as a prohibition, phrased
  "… unless authorized under specific law-enforcement conditions". The word "unless" in
  the claim satisfies the check, although the claim still frames an exception as a ban.
* **Cost of grounded mode:** 853 output tokens per answer (free text 417), p50 29 s
  against 20 s; about one answer per run has a removed claim.
* **Free text with the stricter verifier prompt:** unchanged within noise (15.6 vs 15.4).

**Next for grounded mode:** raise the structured-output cap for the claims writer (1,024 →
2,048 tokens) so q13 actually exercises the condition check; count a claim as calling
something an exception only if it does not also call it prohibited. Then 10 more pod runs
(about USD 0.30).

## Grounded claims cap and exception check (pod3, 11:17–11:29)

**Setup.** Ten grounded runs at `64440f9` on a secure RunPod RTX 4090
(USD 0.89/h, ~15 min of pod time, about USD 0.17), with Ollama `qwen3.5:9b`
(digest `56671c2ab938`). The claims writer has a 2,048-token cap and records
truncation when it falls back to free text. The exception check rejects a claim
that calls an exception prohibited, even if it also calls it an exception.
Both batches used the old retrieval pipeline. Pod3 ran before `43e4390`.

**Results against pod2.**

| metric | grounded-pod3 (n=10) | grounded-pod2 (n=10) |
|---|---|---|
| fully correct (of 16) | 15.1 ± 0.6 [14.0–16.0] | 15.4 ± 0.7 [14.0–16.0] |
| facts coverage | 0.970 ± 0.019 [0.938–1.000] | 0.982 ± 0.020 [0.948–1.000] |
| contradictions | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| invalid citations | 0.037 ± 0.032 [0.000–0.062] | 0.056 ± 0.035 [0.000–0.125] |
| answers with unsourced figures | 0.013 ± 0.026 [0.000–0.062] | 0.019 ± 0.030 [0.000–0.062] |
| verifier give-ups | 0.119 ± 0.046 [0.062–0.188] | 0.075 ± 0.040 [0.000–0.125] |
| answers with removed claims | 1.10 ± 0.74 [0.00–2.00] | 1.00 ± 0.67 [0.00–2.00] |
| p50 latency s (8 at once) | 20.1 ± 2.8 [18.1–27.6] | 29.4 ± 7.5 [22.4–48.6] |
| output tokens / question | 781 ± 62 [728–929] | 853 ± 95 [697–991] |
| LLM calls / question | 4.10 ± 0.09 [4.00–4.28] | 4.20 ± 0.17 [3.94–4.44] |

Fully correct, per question (runs passed / runs):

| question | grounded-pod3 | grounded-pod2 |
|---|---|---|
| q01 | 9/10 ⚠ | 9/10 ⚠ |
| q02 | 10/10 | 10/10 |
| q03 | 10/10 | 10/10 |
| q04 | 10/10 | 10/10 |
| q05 | 2/10 ⚠ | 5/10 ⚠ |
| q06 | 10/10 | 10/10 |
| q07 | 10/10 | 10/10 |
| q08 | 10/10 | 10/10 |
| q09 | 10/10 | 10/10 |
| q10 | 10/10 | 10/10 |
| q11 | 10/10 | 10/10 |
| q12 | 10/10 | 10/10 |
| q13 | 10/10 | 10/10 |
| q14 | 10/10 | 10/10 |
| q15 | 10/10 | 10/10 |
| q16 | 10/10 | 10/10 |
| q17 | 10/10 | 10/10 |
| q18 | 10/10 | 10/10 |

**What the saved answers and traces show:**
* **Fallback fell from 13/160 to 1/160 in-scope answers.** The only pod3
  fallback was q05 in r2. Both structured `Draft` attempts stopped at length
  (2,048 tokens each), and the trace records `claims_fallback: true`,
  `claims_fallback_reason: truncated` and `mode: text`. That answer passed
  and explicitly says the reduction “does not extend … to paragraph 3.”
  Pod2 fell back on all ten q13 answers, one q05 and two q16 answers.
* **q13 passed 10/10 with grounded claims.** Each first draft used 1,061–1,079
  tokens and the verifier accepted all eight claims with their quotes. The
  answers name “bodies governed by public law” and “private entities providing
  public services,” include Annex III points 5(b) and (c), and retain the
  point 2 exception. The writer kept these qualifiers on the first pass in
  every run.
* **q02 passed 10/10, and none of the final answers lists localisation of
  suspects as prohibited.** The check flagged an exception item in every first
  draft. Nine repairs replaced it with other prohibited practices. In r7 the
  repair still said “Prohibited practice 5 (Exception)” and “is prohibited.”
  The check rejected it again, and the final answer showed the removal notice.
* **q05 (5/10 → 2/10) was a retrieval miss.** The amendment
  `Omnibus Art. 1(38) → Article 99` reached the writer in both pod3 passes
  and in none of the eight failures. Pod2 had the same split (five with
  the amendment, five without). In pod3 r1 the amendment appeared in
  the reranker candidates but never reached the writer. All eight failures
  missed the rubric's paragraphs 4 and 5 fact, and r10 also missed the “no”
  to prohibited practices. The answers fell back on Recital 6's “where
  appropriate” or quoted the €1.5m cap “for Union institutions” from Art. 100.
  With the amendment, r2 gave a clear answer in free text. R9 passed with
  claims by saying “applies only to fines under Article 99(4) and (5),” but
  then hedged that “the evidence does not cover whether” the reduction
  applies. The retrieval split accounts for the score drop.
* **q04 now passes 10/10 in both batches.** R8 had the amendment
  and the calculator, and gave the correct €15m result for €800m turnover.
  It also put two tiers in one sentence, “3% of turnover or EUR 15M” and
  “1% of turnover or EUR 7.5M.” The cap check paired the adjacent €15m
  and 1% across the two tiers, the repair kept that wording, and the
  verifier warning reported “EUR 15,000,000 or 1%.” The original rubric recorded
  that pair as a contradiction even though the answer pairs €15m with 3%.
  The wording also blurs the distinction between applying the lower cap
  within each tier and comparing the tiers. Both drafts had zero exception
  flags and neither used fallback.
* **Verifier give-ups rose from 12/160 to 19/160 (0.075 → 0.119).** q05
  accounted for five of the seven extra give-ups (2 → 7). Six pod3 give-ups
  lacked the amendment. The verifier repeatedly challenged Recital 6's
  general extension language or an inference drawn from it, sometimes
  alongside non-verbatim quotes. In the seventh (r9), it challenged the
  correct exclusion even with the amendment present. q04 gave up eight
  times in each batch, usually over quotes that could not be found “word
  for word” in Art. 99, with the cap warning in pod3 r8. The rest of the
  change was q12 (1 → 2, dropped conditions), q16 (0 → 1, non-verbatim
  quote), q02 (0 → 1, the removed exception) and q03 (1 → 0). All 19
  pod3 give-ups followed a repair attempt.

**Next for grounded mode:** repeat the ten runs with `43e4390` retrieval and
track how often q05's amendment reaches the writer, along with q05 correctness
and verifier give-ups. Use q04 r8 to test that the cap check keeps adjacent
paragraphs' amounts and percentages paired correctly. Recheck q02 and q13
from the answers and keep counting truncation fallbacks.

## Summary

This summary covers Runs 1–15 (8 December). Later results are in the dated sections below;
the current figures are in the README's results table.

| | Run 1 | Run 5 (as reported at 10:45) | Run 5 (rescored) | Run 9 | Run 10 | Run 11 |
|---|---|---|---|---|---|---|
| fully correct (rubric) | 10/16 | 15/16 | 13/16 | 15/16 | 14/16 | **15/16** |
| correct (human read) | – | – | – | 14/16 | 14/16 (3 answers re-read) | **14/16** (+1 partly) |
| contradictions (rubric) | 0 | – | 3 | 0 | 1 | **0** |
| invalid citations | n/a | "0%" | 1/16 | 0/16 | 0/16 | 1/16 |
| citation check level | – | label | label | label | label | paragraph |
| verifier first-pass accept | 57% | – | 11/16 | 10/16 | 12/16 | 10/16 |
| crashes | 2 | 0 | 0 | 0 | 0 | 0 |
| LLM calls / question | – | 4.7 | 4.7 | 4.8 | 4.3 | 4.7 |
| output tokens / question | 641 | 406 | 406 | 456 | 408 | 395 |
| p50 / max latency | 19.9 / 60.0 s | 14.3 / 40.9 s | 14.3 / 40.9 s | 13.7 / 59.6 s | 13.4 / 58.4 s | 13.6 / 31.7 s |

12 December rubric (before the q10 repair) and grounding metrics from replay:

| | Run 11 (rescored) | Run 13 (figure check) | **Run 15 (quote-backed claims)** |
|---|---|---|---|
| fully correct (12 December rubric) | 15/16 | 14/16 | **14/16** |
| correct (human read) | 14/16 (+1 partly) | 13/16 (+2 partly) | **13/16** (+1 partly) |
| answers with a figure in no source | 1/16 | 0/16 | **1/16** |
| claims whose quote is not in the source (first drafts) | – | – | 3/71 (repaired) |
| answers with a caveat | 1/16 | 1/16 | **0/16** |
| fine-tier misattributions (code) | 0 | 0 | 0 |
| evidence recall | 0.81 | 0.69 | 0.69 |
| LLM calls / question | 4.7 | 4.2 | 4.1 |
| output tokens / question | 395 | 396 | 696 |
| p50 / max latency | 13.6 / 31.7 s | 14.0 / 37.9 s | 18.7 / 56.8 s |

## Lessons

1. **Read the failures, not just the score.** The worst failures had boring causes: a
   token cap, a citation regex, an enum without descriptions, a truncation constant.
   Each one showed up only in the per-question answers and traces.
2. **Calibrate a component against end-to-end quality.** The reranker disagreed with
   the LLM grader, which looked like a reason to keep the grader. The ablation showed
   the grader was the weaker judge.
3. **Measure latency per node and per token before optimising.** Decode tokens, not
   prompts, retrieval or the number of nodes, set the latency.
4. **The evaluation needs review too.** A keyword rubric rewarded "€35m or 3%", and a
   metric that silently read an empty field reported 0% invalid citations. An
   independent reviewer reading the raw answers caught both. The fix is part of the
   method now: contradiction checks, provenance per run, and a human read of the final
   answers.
5. **A stricter check needs its false-positive rate measured.** Run 8 made the verifier
   "safer" and it rejected 15 of 16 good answers. Every new rule got a regression test
   from the trace that exposed it.
6. **Use real traces as documentation, and read them.** Generating the worked example
   from a real trace exposed a wasted replan that the aggregate scores hid (Run 10).
7. **Edits to the evaluation set need the same care as code.** A regex edit silently
   deleted two questions (q17, q18); the reviewer, not a test, noticed. Now re-scoring
   checks ids against the gold set, and a test checks the scenario file.

## Known remaining failures and next steps

* **Quote-backed claims drop qualifiers** (pod repeats: q13 10/10, q02 8/10). The quote
  is checked, the paraphrase is not. Next: require the claim to keep the quote's scope
  words (who, unless, except, only), or show the verifier the quote with the claim side
  by side and ask specifically about lost conditions.
* **Genuine quotes read out of context** (Run 15: q02 lists an exception as a
  prohibition; q05 omits that Art. 100 covers only Union institutions). Next: show the
  checker the sentence around each quote.
* **Planner query variance** causes the remaining retrieval misses (q05, q10). Next:
  also search with the user's question.

* **Small development set:** 16 in-scope questions by one author, used throughout
  development. Next: an independently written held-out set of 50+ questions, scored
  for claim support by a human or an LLM judge.
* **Misattributed tiers (q16):** the verifier notices them only as "missing evidence",
  which triggers a replan, not a repair. Next: a deterministic check that maps each fine
  tier in the answer to the Art. 99 paragraph that sets it.
* **Retrieval variance on planned queries (q05, q14):** add the original question as a
  second query per search, and make the replan fallback search with the question rather
  than the verifier's text.
* **Verifier false alarms:** the 9B verifier sometimes questions correct legal
  reasoning (q04 in Run 9; accepted after a repair in Run 10). The answer is returned
  with an explicit note rather than silently, but the note can mislead.
* **Long enumerations:** Art. 5 spans several chunks, so lists can come back
  incomplete. Next: neighbour-chunk expansion.

## Pod4 regression diagnosis (9 December 2026, 11:58–12:24)

Pod4 ran `b335501` on a secure RunPod RTX 4090 at USD 0.89/h, approximately USD 0.39
for the pod. Ollama served `qwen3.5:9b`, GGUF Q4_K_M, digest `56671c2ab938`.
All four groups used concurrency 8 and question-set hash `9be848555f40`. The table
uses the current rubric, with mean ± sample standard deviation and range
across runs. Each run had 16 in-scope questions and two refusal questions.

| metric | grounded-pod4 (n=10) | grounded-pod3 (n=10) | free-text-pod4 (n=5) | free-text-pod2 (n=5) |
|---|---|---|---|---|
| fully correct (in scope) | 15.3 ± 0.7 [14.0–16.0] | 15.1 ± 0.6 [14.0–16.0] | 14.2 ± 0.4 [14.0–15.0] | 15.6 ± 0.5 [15.0–16.0] |
| facts coverage | 0.977 ± 0.029 [0.906–1.000] | 0.970 ± 0.019 [0.938–1.000] | 0.950 ± 0.028 [0.938–1.000] | 0.983 ± 0.027 [0.938–1.000] |
| contradictions | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.062 ± 0.000 [0.062–0.062] | 0.000 ± 0.000 [0.000–0.000] |
| invalid citations | 0.087 ± 0.053 [0.000–0.188] | 0.037 ± 0.032 [0.000–0.062] | 0.212 ± 0.056 [0.125–0.250] | 0.075 ± 0.028 [0.062–0.125] |
| answers with unsourced figures | 0.000 ± 0.000 [0.000–0.000] | 0.013 ± 0.026 [0.000–0.062] | 0.013 ± 0.028 [0.000–0.062] | 0.000 ± 0.000 [0.000–0.000] |
| verifier give-ups | 0.075 ± 0.040 [0.000–0.125] | 0.119 ± 0.046 [0.062–0.188] | 0.100 ± 0.034 [0.062–0.125] | 0.075 ± 0.052 [0.000–0.125] |
| answers with removed claims | 1.00 ± 0.82 [0.00–2.00] | 1.10 ± 0.74 [0.00–2.00] | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] |
| p50 latency (s) | 35.5 ± 4.3 [29.0–43.5] | 20.1 ± 2.8 [18.1–27.6] | 22.9 ± 2.4 [20.6–26.2] | 20.1 ± 1.2 [19.0–21.7] |
| output tokens / question | 862 ± 88 [741–1016] | 781 ± 62 [728–929] | 493 ± 42 [441–532] | 417 ± 34 [381–463] |
| LLM calls / question | 4.26 ± 0.14 [4.11–4.50] | 4.10 ± 0.09 [4.00–4.28] | 4.47 ± 0.14 [4.33–4.67] | 4.12 ± 0.13 [3.94–4.28] |

Per question (passed / scored runs, correct refusal for out-of-scope questions):

| question | grounded-pod4 | grounded-pod3 | free-text-pod4 | free-text-pod2 |
|---|---|---|---|---|
| q01 | 8/10 ⚠ | 9/10 ⚠ | 5/5 | 4/5 ⚠ |
| q02 | 10/10 | 10/10 | 0/5 ⚠ | 5/5 |
| q03 | 9/10 ⚠ | 10/10 | 1/5 ⚠ | 4/5 ⚠ |
| q04 | 10/10 | 10/10 | 5/5 | 5/5 |
| q05 | 6/10 ⚠ | 2/10 ⚠ | 5/5 | 5/5 |
| q06 | 10/10 | 10/10 | 5/5 | 5/5 |
| q07 | 10/10 | 10/10 | 5/5 | 5/5 |
| q08 | 10/10 | 10/10 | 5/5 | 5/5 |
| q09 | 10/10 | 10/10 | 5/5 | 5/5 |
| q10 | 10/10 | 10/10 | 5/5 | 5/5 |
| q11 | 10/10 | 10/10 | 5/5 | 5/5 |
| q12 | 10/10 | 10/10 | 5/5 | 5/5 |
| q13 | 10/10 | 10/10 | 5/5 | 5/5 |
| q14 | 10/10 | 10/10 | 5/5 | 5/5 |
| q15 | 10/10 | 10/10 | 5/5 | 5/5 |
| q16 | 10/10 | 10/10 | 5/5 | 5/5 |
| q17 | 10/10 | 10/10 | 5/5 | 5/5 |
| q18 | 10/10 | 10/10 | 5/5 | 5/5 |

### Scoring and evidence

Before editing, we rescored temporary copies of all 15 pod3/pod2 comparison runs
with the pod4 scorer, then all 15 pod4 files with the `64440f9` scoring module and
its matching dependencies. **Zero of 540 pass/fail decisions changed.** All 60
out-of-scope rows were correct refusals. The scorer refactor's refusal handling
does not explain any of the three drops. The deterministic development rubric and
the graph verifier are distinct: a verifier acceptance can still contain a wrong answer.

Retrieval-only evaluation used a detached `64440f9` worktree with its own copy of
the old index (`684104b0f0e8`) and HEAD (`f6dd9f5`) with a separately rebuilt index
(`a49e1a1ed8b9`), from the same raw corpus and cached models. On the raw questions,
top-five reranked article recall was 1 at both revisions for q02, q03 and q16.
Replaying the actual planner and rewrite strings through retrieval, reranking, linking
and grading exposed differences within those articles.

- **q02 — retrieval order plus a longstanding rubric defect.** Every run searched
  “Article 5 prohibited practices list”. The old top four were Art. 5 parts 3, 0,
  9 and Omnibus Recital 10. Pod4 showed Art. 5 parts 0, 3, 6 and 8. Part 0 ends
  with “the social score leading to either or both of the following”. Part 1 supplies
  those outcomes. Part 3 opens with an exception to the remote biometric identification
  ban. All five pod4 free-text answers joined the fragments into “social scoring
  leading to the localisation or identification of a person suspected” of a crime.
  The verifier accepted the repaired answers. Grounded r1 instead named manipulation,
  exploiting vulnerabilities, and social scoring “that leads to specific adverse
  outcomes”, plus two amended practices. All ten grounded answers missed the old
  third keyword group. All ten pod3 grounded passes got that keyword from “predicted
  characteristics” *within social scoring*. The apparent ten-answer loss conflates
  a paraphrase with the real free-text error.
- **q03 — the combined rerank query removed the applicable fine tier.** For the shared
  query “Article 99 fines calculation method SME turnover”, Art. 99 part 0, containing
  paragraph 3, scored 2.02 at `64440f9`. It was still a HEAD candidate, but scoring
  the query plus the full SME scenario gave it −0.92, below the 1.0 floor. Part 1,
  containing paragraphs 4–6, survived at 1.43. With the same HEAD candidates and
  the focused query alone, part 0 scored 2.02 again. Pod3 retrieved part 0 in 10/10
  runs, pod4 in 1/10 grounded and 0/5 free-text. All four free-text failures had the
  correct €2.8m tool output. R1 instead chose “the 3% rate (€1,200,000)” and called
  the tool result “a hypothetical or amended scenario”. Its final verifier warning
  says “fine amount EUR 2,800,000 not stated”.
- **The two grounded q03 misses had different immediate causes.** In r1 the planner
  supplied `operator_obligation` and the calculator correctly returned €1.2m for
  those arguments. Pod2 free-text also made this mistake once. The refactor made the
  plan's violation type optional, but the logged r1 type was explicitly wrong, and the
  traces do not establish that the schema change caused it. In r5 the answer gave
  €2.8m. Both versions of the cap checker misread “(EUR 15M/EUR 7.5M) … (3%/1%)”
  as €7.5m or 3%, triggering a repair and a scored contradiction. Several other
  nominal passes hedged about whether Art. 5 was covered.
- **q16 — a wording miss, with additional distraction from retrieval.** Grounded r2,
  r7 and r8 gave both required tiers and said “one must know the specific breach
  committed, the company size … and the worldwide annual turnover”. The verifier
  accepted each after repairing a non-verbatim quote. Their only missed fact was the
  dependency keyword group. In the saved search for “Article 99 administrative fines
  amounts”, Art. 100 moved into ranks 2 and 5, and the writer added Union-institution
  fines. The tier tool and its figures were present throughout.
- **q05 and q01.** The operative Art. 99(6a) text reached the writer in the two pod3
  grounded passes and the six pod4 grounded passes. In those six pod4 traces the first
  Art. 99(2) search retained only Recital 6. The rewrite recovered Art. 99 and pulled
  in its amendment. In a pod4 miss, r1 says the
  Omnibus extends support “where appropriate” from Recital 6 and cannot establish
  which penalties qualify. Free-text stayed at 5/5, although r1 treated Art. 100 as
  a general prohibited-practice fine. The smaller q01 grounded change (9/10 to 8/10)
  also has a precedent in pod3. Pod4 r3 and r10 used the tier overview, giving
  “EUR 15,000,000 or 3%” without a computed €60m. The saved plan lacks a specific
  fine type. A batch this size does not establish a new q01 failure mechanism.

### Latency

Grounded p50 rose from 20.1 to 35.5 s. The table below sums trace events per question
over the 180 questions in each grounded group. Parallel subtasks overlap, so the node
means describe workload and cannot be added to reproduce the median.

| Node | Calls, pod3 → pod4 | Mean wall s/question, pod3 → pod4 | Output tokens/question, pod3 → pod4 |
|---|---:|---:|---:|
| Guard | 180 → 180 | 1.54 → 3.64 | 11 → 11 |
| Planner | 160 → 161 | 2.22 → 3.67 | 55 → 56 |
| RAG rewrite | 6 → 41 | 0.04 → 0.72 | 1 → 9 |
| Synthesizer | 197 → 194 | 16.93 → 28.83 | 682 → 757 |
| Verifier | 195 → 191 | 1.39 → 2.37 | 32 → 30 |

The writer accounted for about 75 of the 81 extra output tokens per question and
11.9 s of additional mean node time. Across all nodes q03 grew from 576 to 1,950
tokens and q16 from 1,010 to 1,663 per answer. Pod4 had fewer writer calls overall,
but its non-repair writer calls averaged 698 tokens versus 618. Writer decode time
per question rose from 16.34 to 27.54 s. Observed per-call decode throughput
(total tokens divided by summed Ollama decode seconds) fell from about 42 to 27
tokens/s. The traces establish slower service at concurrency 8, including for the
unchanged guard. They do not identify a unique hardware or scheduling cause.

RAG rewrites accounted for the net increase in grounded call count. Pod4 made 20
on q05, 11 on q03 and 10 on q04 after the reranker found too few qualifying hits.
Pod3 made six, all on q08. CPU reranking itself fell from 0.72 to 0.41 s per
question. In free text, rewrites rose from 5 to 21, writer calls from 97 to 105
and writer output from 316 to 383 tokens/question. Mean writer time rose from
13.60 to 17.88 s.

### Changes and offline verification

- The original question, explicit provisions and headings still feed candidate fusion.
  The cross-encoder now grades the focused subtask. If the user names the Omnibus
  and the planner drops it, the rerank query retains the amendment name. When a
  selected chunk ends in a list opener, its consecutive candidate can take the next
  evidence slot using its own relevance score. This puts the social-scoring outcomes
  and the untargeted-scraping prohibition directly after Art. 5 part 0.
- The planner instructions distinguish operating a prohibited system from breaching
  operator duties. The cap checker respects parentheses separating lists of amounts
  and rates. q02 now counts any three distinct practice groups and flags the observed
  social-scoring/biometric-exception contradiction. q16 accepts a request for the
  breach to determine the applicable tier. Both required amounts remain mandatory.
- Replaying the **initial pod4 plans** through the patched RAG graph and evidence
  builder put Art. 5 part 1 in the writer's q02 evidence, Art. 99(3) in q03, and
  the operative Omnibus “paragraphs 4 and 5” in q05, each in **15/15** plans.
  Art. 100 dropped out of the q16 writer evidence in all 15. Across q02, q03, q04,
  q05 and q16 none of the initial plans needed a rewrite.
- **Rescoring the existing answers with the amended development rubric** yields
  grounded q02 10/10, q03 9/10 and q16 10/10. Free-text q02 stays 0/5 on the actual
  contradiction and q03 stays 1/5. These are the same saved answers. The tables above
  now use the same revised rubric. Only retrieval and scoring were replayed;
  post-fix generation accuracy and pod latency remain unmeasured. The Mac mini's MLX
  NVFP4 quantization differs from the pod's GGUF Q4_K_M.
- Six new regression cases cover list continuation, focused and amendment-aware
  reranking, separated fine tiers, and the two rubric corrections. All 92 tests and
  the Ruff check passed.

## Passage-level retrieval eval and model bake-off (10 December 2026)

`eval/retrieval_eval.py` runs the agent's retrieval path without the LLM and scores
gold *chunks*, not articles. The dev gold sits in `eval/gold_passages.yaml` (paragraph
level, with quotes; "any three of the Article 5(1) practices" for q02). The held-out and
external gold comes from their `# source:` comments. Dev questions replay the 157 distinct
search queries the planner wrote in the saved runs, weighted by frequency. The final
metric, **writer**, is gold among the passages the writer is actually shown, after the
per-search caps and the context budget of `src/aiact/evidence.py`. The selection rule was
fixed before the run: arms are chosen on dev planner queries; held-out and external are
reported only. Codex (gpt-6-astra) reviewed the harness twice. Its fixes corrected three
dev gold labels, made the floor calibration weighted and tie-aware, and moved the context
metrics to what the writer receives.

Results on dev planner queries (baseline: bge-small, MiniLM-L6, floor 1.0):

- **Embeddings do not matter here.** None of nine models (bge-base and bge-large with
  instructions, arctic-m, nomic-v1.5, granite-small-r2, gte-base, mxbai-large,
  Qwen3-Embedding-0.6B) moved evidence by more than ±0.01; candidate recall@20 is
  0.89–0.92 for all of them. The deterministic query layer (BM25 with breadcrumbs,
  explicit references, headings) carries first-stage recall.
- **Reranker swaps give small gains.** MiniLM-L12: +0.04 evidence (CI above zero);
  jina-tiny +0.08 (CI above zero); see the note on the selection rule below.
  bge-reranker-v2-m3 is best on held-out top@5 (+0.07, 7 wins / 2 losses), but its dev CI
  includes zero and it is ~30x slower. With no reranker, ranking is worse (external top@5
  −0.20).
- **The floor is the main loss.** The 1.0 floor drops gold passages the reranker already
  ranked in its top 5:

  | Floor | gold to writer | passages / search | characters / search |
  |---|---|---|---|
  | 1.0 | 0.660 | 5.0 | 5.3k |
  | 0.5 / 0 | 0.724 | 5.2 / 5.4 | 5.5k / 5.7k |
  | −2 | 0.747 | 5.8 | 6.2k |
  | none (−10 equivalent) | 0.765 (8 wins / 0 losses) | 5.9 | 6.3k |

  On raw held-out questions the 1.0 floor is harsher still (writer 0.333 vs 0.708 with
  no floor): a whole case description scores below it even when the right passage ranks
  first. The graph never reranks on the raw question, so this overstates the production
  effect.

**The pre-registered rule was not applied as written.** The rule (in
`eval/retrieval_eval.py`) says an arm replaces the baseline if its dev/planner evidence
gain has a 95% CI above zero and its held-out top@5 is not lower by more than that CI's
half-width. Three arms meet it in `eval/results/retrieval-passages-bakeoff.md`:

| arm | dev/planner evidence gain [95% CI] | half-width | held-out top@5 change |
|---|---|---|---|
| rr:none (no reranker) | +0.159 [+0.051, +0.291] | 0.120 | −0.078 |
| rr:minilm-l12 | +0.042 [+0.003, +0.096] | 0.047 | +0.036 |
| rr:jina-tiny | +0.084 [+0.008, +0.196] | 0.094 | −0.026 |

None of them was adopted, and the earlier text above mentioned only MiniLM-L12. The
reasons were judgement calls made after seeing the results, not part of the rule: with
no reranker, external top@5 falls by 0.20 (CI [−0.40, −0.05], 0 wins / 4 losses) and
held-out loses on 9 questions against 5 wins; jina-tiny loses on held-out (3 wins / 5
losses) and on dev questions; MiniLM-L12's gain is the smallest and its CI nearly
touches zero. The floor arms showed a larger effect than any reranker swap, so the floor was therefore taken to the end-to-end A/B and the reranker was left as it is.
The latency of MiniLM-L12 and jina-tiny was not measured, so latency is not a reason
that can be cited for them. The rule should have said what happens when several arms
qualify, or the arms should have gone to the end-to-end A/B.

Retrieval cannot price what the floor also does: it triggers the retry loop, and it keeps
weak passages from the writer. Floors −2 and none therefore go into the end-to-end A/B
(`docs/AB_PLAN.md`) next to 1.0, decided on held-out novel fully correct answers, with
refusals checked.

## Deterministic evidence completion (step 5, 10 December 2026)

A new graph node, `complete_evidence` (`src/aiact/graph/completion.py`), runs between the
subtasks and the writer without an LLM. It adds provisions the question names and the
legal bases the fine and deadline tools cite, when the writer would not see them. For
list questions ("Which practices are prohibited? Name at least three") it adds the rest
of the list paragraph in document order. Completed AI Act provisions bring the Omnibus
points that amend them, just as retrieval does. `COMPLETE_EVIDENCE=false` turns it off.

`eval/plan_replay.py` replays the planner's saved first-round plans (dev) through the
real `run_subtask` with RAG retries off, so no LLM is called. For held-out questions it
uses a synthetic plan: the raw question as one search plus the rubric's tool calls. It
measures gold among the passages the writer is shown, with the whole plan sharing the
context budget:

| Floor | dev: off -> on (paired, wins/losses) | held-out: off -> on | passages per plan |
|---|---|---|---|
| 1.0 | 0.745 -> 0.883 (+0.137 [+0.051, +0.231], 7/0) | 0.552 -> 0.682 (10/0) | 5.2 -> 5.4 |
| -2 | 0.774 -> 0.901 (+0.126, 7/0) | 0.635 -> 0.766 (10/0) | 5.8 -> 6.0 |
| -10 | 0.786 -> 0.904 (+0.118, 7/0) | 0.708 -> 0.781 (7/1) | 5.8 -> 6.1 |

Most of the gain comes from the tools' legal bases: Art. 99 paragraphs for fine
questions, and Art. 113 or Omnibus Art. 1(40) for deadlines. The one loss is h51 at
floor -10. Its plan already filled the context budget (7.2k of 7.7k characters), and the
completed provisions, which rank with each search's second passage, pushed out
lower-ranked passages that held gold. Codex (gpt-6-astra) reviewed the branch. All 13
findings held and are fixed, among them amendment links for completed provisions, a list
allowance above the search top-k, annex sections, fine-tier bases, and a node that
cannot fail the answer.

## End-to-end A/B on rented GPUs (step 7, 10 December 2026, 18:05–19:45)

The plan is in `docs/AB_PLAN.md`, fixed before the run. Four arms:

- **A:** the system before the review and build work (tag `ab-before`, 47dc238), run from its own worktree.
- **B:** the final system (78facc2), rerank floor 1.0.
- **C:** B with floor −2.
- **D:** B with no floor (−10).

Free text: 5 runs per arm on dev (18 questions), held-out (52) and external (20).
Grounded: 3 runs per arm on held-out. All arms were rescored with the current
rubric (`*.rescored.json`). The original summary in `eval/results/ab-step7-summary.md`
predates rescoring. The raw runs (127 MB) are in
`eval/results/ab-step7-runs.tar.gz`.

**How it ran.**
* All runs used the same Ollama model build on every pod (GGUF Q4_K_M, digest
  `56671c2ab938`), 8 parallel slots, 8 concurrent questions per run.
* Each round ran on its own pod, with all four arms one after another on that pod. So
  every arm comparison within a round is on the same hardware. Rounds: 1 L40S, 2 RTX
  4090, 3 RTX 5090, 4 and 5 RTX PRO 6000 (Blackwell). Grounded rounds 1–2 ran on one
  RTX PRO 6000 and round 3 on the other.
* 72 runs, 0 errors, every run in the requested mode.
* Cost for the step: about USD 5.9, including two false starts. Total RunPod spend:
  about USD 7.2 of the USD 25 cap.

**A false start worth recording: the H200 was slower.** To speed up, all four arms ran
at once on one H200 with 32 Ollama slots. The model first loaded on the CPU: Ollama
reserved 32 slots at the model's default 262k context, which did not fit. With an 8k
context it ran on the GPU, but each stream decoded at 5.6 tok/s. The total was about 95
tok/s, below the about 120 tok/s an L40S delivered with 8 slots. This model (a hybrid
with linear-attention layers) batches poorly in llama.cpp beyond about 8 streams, and a
6 GB model cannot use the H200's bandwidth. The faster way was several cheaper pods with
one round each. The 32-slot setting, not the GPU, was the mistake; the H200 at 8 slots
was not measured. `runpod.sh` now sets an 8k context on pods, has a `down-one` command
and a GPU price list, and lets `OLLAMA_PARALLEL` set the number of slots.

### Results: free text, fully correct (mean ± sd over 5 runs)

| set | A before | B final, floor 1.0 | C floor −2 | D no floor |
|---|---|---|---|---|
| dev (of 16) | 16.0 ± 0.0 | 14.8 ± 0.4 | 14.8 ± 0.8 | 14.8 ± 0.4 |
| held-out (of 48) | 35.8 ± 1.9 | 37.4 ± 1.5 | 38.4 ± 1.7 | 38.4 ± 1.8 |
| external (of 20) | 14.8 ± 1.1 | 13.6 ± 1.5 | 13.8 ± 0.8 | 13.8 ± 0.4 |

Every out-of-scope question was refused by every arm. Contradictions averaged at most
2% and unsourced figures at most 0.4% per arm on every set. On held-out, invalid citations
fell from 9.2% (A) to 5.4% (B) and 2.9% (D).

**Paired differences on the primary metric** (held-out novel questions, n=38; question
bootstrap, 95% CI):

| comparison | difference in pass rate | 95% CI |
|---|---|---|
| B − A | +0.042 | [−0.053, +0.147] |
| C − B | +0.026 | [−0.016, +0.074] |
| D − B | +0.026 | [−0.005, +0.063] |
| D − C | 0.000 | [−0.021, +0.021] |

**Grounded, held-out (3 runs):** A 32.0 ± 1.0, B 34.3 ± 0.6, C 34.3 ± 1.2, D 34.3 ±
0.6 of 48. Invalid citations fell from 2.8% (A) to 0. The final code removes unquoted
claims from about 4 answers per run, against 0.3 for A; its grounding checks are
stricter.

### Decision on the rerank floor

By the rule fixed before the run, a lower floor replaces 1.0 only if its paired gain over
B on held-out novel questions has a CI above zero. Both gains are +0.026. D comes closest
with a lower bound of −0.005. **The floor stays at 1.0.** D ties C on held-out
accuracy and has a slightly higher contradiction rate (1.2% versus 0.8%).
So the direction agrees with the retrieval eval, but five runs cannot separate it from
noise.

### A regression the A/B found: q01 (Annex III vs Annex I)

On dev, A scores 16/16 every run and the final arms about 14.8. The difference is q01
(CV screening): 5/5 for A, 0–1/5 for B, C and D. In all 15 final-arm runs the planner
asked the deadline tool for `high_risk_annex_i` (2 August 2028) instead of
`high_risk_annex_iii` (2 December 2027). The cause is review fix F4. It replaced the
planner prompt's example query ("Article 6 Annex III employment recruitment high-risk")
with a neutral template, because the planner copied the example into unrelated
questions. Without the example, "we sell a CV-screening tool" reads as a product, and
Annex I is the "products" annex.

Two fixes failed before one worked; dev and probe questions only:

1. **Annex III area names in the deadline tool's labels.** q01 still chose Annex I.
2. **Area names in the planner prompt.** This fixed q01, but the planner copied
   "employment and workers management" into q10's search (credit scoring). Retrieval
   then missed Annex III(5)(b), and q10 failed 3/3: F4's copying problem again.
3. **The rule alone (kept):** "Annex III depends on what the system is used for, also
   when it is sold as a product or a tool; Annex I is only for AI that is a safety
   component of a product regulated by EU product-safety law." No lists, no example to
   copy. Probes: q01, q05 and q10 correct 3/3 each.

Verification of the kept fix, B configuration, 3 runs on one RTX PRO 6000:

| set | fix | B | A |
|---|---|---|---|
| dev (of 16) | 15.7 ± 0.6 | 14.8 | 16.0 |
| held-out (of 48) | 39.0 ± 2.0 | 37.4 | 35.8 |
| external (of 20) | 12.7 ± 0.6 | 13.6 | 14.8 |

q01 is correct in 3/3 runs. The fix trails A on dev and leads on held-out
(fix − A across all 52 questions +0.062 [−0.023, +0.153], in scope
+0.067 [−0.024, +0.161], novel +0.060 [−0.053, +0.175]). Held-out and external were only
reported: the fix was chosen on dev and probes.

Two limits on this table. First, the fix has 3 runs on one pod, while A to D have 5
interleaved rounds on five different GPU types, so the fix column is not measured the
same way as the others; it would need the same 5 rounds to be compared fairly. Second,
the means hide per-question changes in both directions. Against B (passed runs out of
scored runs):

| question | B | fix | direction |
|---|---|---|---|
| h05 | 2/5 | 2/3 | better |
| h23 | 5/5 | 3/3 | tied |
| h52 | 2/5 | 2/3 | better |
| h41 | 0/5 | 3/3 | better |
| h35 | 5/5 | 0/3 | worse |
| h43 | 5/5 | 2/3 | worse |
| x04 | 1/5 | 3/3 | better |
| x10 | 1/5 | 2/3 | better |
| x13 | 4/5 | 1/3 | worse |
| x15 | 2/5 | 0/3 | worse |
| x16 | 4/5 | 1/3 | worse |
| x20 | 5/5 | 1/3 | worse |

Four questions that B answered correctly in most runs (h35, x13, x16, x20) fall to
0 or 1 of 3 with the fix. With 3 runs each, some of this can be run-to-run variance,
but the size of the drops on h35 and x20 is unlikely to be noise alone. We did not
investigate these drops further in step 7. This is the main reason the fix
should be re-run over the same 5 interleaved rounds before its held-out number is
quoted next to the others.

### External set: the final system is not better than the old one

On the 20 external benchmark questions the final arms score 13.6–13.8 and the fix 12.7,
against 14.8 for A. Every comparison with A crosses zero (fix − A −0.107 [−0.303, +0.090]), but no
version beats A there. Per question:

* **x04** (how long to keep technical documentation): the final planner (B to D) calls
  the deadline tool for Annex I instead of searching. It is the same class of planning
  error as q01. The fix arm happens to pass x04 in 3/3 runs (B: 1/5), although its rule
  is about Annex III versus Annex I and not about retention periods; a dedicated
  duration rule came later (next section).
* **x15:** with identical plans, some final-code runs miss the gold provision. Cause not
  yet found.
* **x03, x07:** the final answers are shorter (about 190 against 320 output tokens on
  x03, 310 against 400 on x07) and leave out a fact A's answers stated.

The external set is reported only. These causes are recorded, not tuned against;
fixing them on this set would make it a development set.

### What the A/B says about the build work

The [A/B plan](AB_PLAN.md) used accuracy on the 38 novel held-out questions as the
primary metric for choosing the reranker floor. The original floor of 1.0 stayed in
place, but the held-out set still informed that decision. The final system leads the
old one in every held-out comparison.
* free text: +1.6 to +2.6 questions;
* grounded: +2.3;
* the fix: +3.2 (3 runs on one pod, with the per-question regressions listed above).

None of these is significant at 5 runs. The novel stratum used for these comparisons
(n = 38) includes the four out-of-scope refusal questions h47 to h50, which every arm
passes in every run; they add no difference and make the paired intervals slightly
narrower than an in-scope-only comparison (n = 34) would. The bootstrap resamples
questions only: each question's pass rate over its runs is treated as exact, and the
variation between rounds and GPU types is not part of the intervals. Grounding got stricter: invalid citations are
down and claims without a quote are removed. Dev shows one real regression (q01), now
fixed. On the external set no version beats the old system. That is the honest result:
the review work improved robustness and grounding, but at this sample size it did not
measurably raise accuracy, and it introduced planner errors that a prompt example had
been hiding.

## Duration questions: deadline tool versus retention periods (10 December 2026, local)

The step 7 A/B showed one planner mistake on the external set (x04): asked how long technical documentation must be kept, the planner called the deadline calculator, which gives the dates from which obligations apply, instead of searching the text. The external set is report-only, so a separate development set was written for this kind of question: `eval/dev_durations.yaml`, ten new questions written from the AI Act text. Eight ask for a period inside a provision (keeping the declaration of conformity or logs, the importer's copies, the serious-incident reporting limits, the length of real-world testing, and access to logs on a reasoned request); two are controls that do need the deadline calculator, so a fix cannot simply stop using it. One of them, d08 on access to logs by a competent authority, is in the same area as external question x15. External x15 is therefore no longer fully independent of this work.

All runs were local on the Mac mini (Ollama with MLX), three free-text runs per set, so they compare with each other and not with the GGUF pod runs of step 7.

Baseline on main (1a487ea): 29 of 30 answers fully correct. The planner added a deadline lookup to 7 of the 8 duration questions in every run. The search usually ran alongside it, so the answer still came out right, but in one run of d01 the deadline result crowded out the ten-year retention period. On d08 the planner put an invented article number ("Article 34") into its search query, and Article 21 was never retrieved in any run; the answer passed on other articles that carry the same rule.

Change: one sentence in the planner prompt. The "deadline" kind is now described as the date from which an obligation starts to apply, and not for how long something must be kept, how soon it must be reported or how long it may last, because those periods are in the legal text and need a search. No examples or lists were added.

A second change was tried and dropped: telling the planner to name an article in a search query only when the question names it or it is a listed key provision. It did not stop the invented article numbers (d08 still searched "Article 34" or "Article 28") and dev q10 failed in all three runs, once on a real wrong answer where the queries lost the topic of the question. With the deadline rule alone:

| set | baseline | with the rule |
|---|---|---|
| duration questions, fully correct | 29/30 | 30/30 |
| duration questions with a deadline call (of 8, per run) | 7, 7, 7 | 1, 2, 2 |
| controls d09 and d10 (deadline needed) | 6/6 | 6/6 |
| d08 recall of Article 21 | 0 in 3 runs | 0 in 3 runs |
| dev set (questions.yaml), fully correct | not run locally | 16/16 in all 3 runs |

The dev set result matches arm A and is not below the step 7 fix (15.7 of 16 on pods), though the hardware differs. Unresolved: the invented article number on d08. It would need a change to how explicit article references in a query are trusted, which is a larger change than this one and was left for later. Raw runs of the dropped variant are in `eval/results/durfix-v1/`.


## Agent versus plain RAG (step 8, 11 December 2026, 09:20–10:25)

Goal: measure whether the multi-step agent beats plain RAG on the same retriever and model, beyond satisfying the brief. Step 7 had measured plain RAG on the dev questions only, with older code.

Setup: two RTX 4090 pods (secure cloud, USD 0.89/h each), Ollama with `qwen3.5:9b` GGUF digest `56671c2ab938`, the same build as steps 4–7. Free-text mode, all three sets (18 dev, 52 held-out, 20 external), 5 rounds per arm, arms interleaved per set (`scripts/ab_run.sh`):

* G: the agent on `arch-fixes` (1494abf), the code after the architecture review.
* H: plain RAG (`run_eval.py baseline`): hybrid retrieval and cross-encoder rerank on the question, then one synthesizer call. No guard, planner, tools, amendment linking, evidence completion or verifier.
* J: G plus two fixes found while analysing G against H (branch `routing-fixes`, d00669b), run after G and H on one of the two pods.

Cost: about USD 1.25; RunPod total about USD 11.3 of the USD 25 cap.

Fully correct (in scope), mean of 5 rounds, and other per-answer rates:

| | G agent | J agent + fixes | H plain RAG |
|---|---|---|---|
| dev (of 16) | 15.8 | 15.6 | 8.6 |
| held-out (of 48) | 38.2 | 40.2 | 33.6 |
| external (of 20) | 13.4 | 17.6 | 16.6 |
| held-out facts covered | 87% | 92% | 81% |
| held-out answers with a figure found in no source | 0% | 0% | 15.8% |
| dev answers with a figure found in no source | 1.3% | 0% | 12.5% |
| held-out answers with an invalid citation ² | 1.7% | 4.6% | 9.2% |
| held-out verifier give-ups ("not verified" note) | 20.0% | 17.8% | – |
| held-out p50 latency | 20.6 s | 26.0 s | 2.9 s |
| held-out LLM calls per question | 4.22 | 4.77 | 1.00 |

Pass-rate differences and 95% CIs from the five saved rounds per arm. `eval/aggregate_runs.py`
resamples paired questions 10,000 times with seed 0. The all-question scores count
correct refusals on q17, q18 and h47–h50, which plain RAG always fails. The in-scope
scores use the same questions as the fully correct counts above.

| Set (all / in scope) | Comparison | All questions | In scope only |
|---|---|---|---|
| Dev (18 / 16) | H − G | −0.511 [−0.744, −0.289] | −0.450 [−0.688, −0.213] |
| Dev (18 / 16) | H − J | −0.500 [−0.722, −0.278] | −0.438 [−0.662, −0.212] |
| Held-out (52 / 48) | H − G | −0.165 [−0.315, −0.019] | −0.096 [−0.242, +0.050] |
| Held-out (52 / 48) | H − J | −0.204 [−0.346, −0.065] | −0.138 [−0.275, −0.004] |
| External (20 / 20) | H − G | +0.160 [−0.030, +0.360] | +0.160 [−0.030, +0.360] |
| External (20 / 20) | H − J | −0.050 [−0.160, +0.020] | −0.050 [−0.160, +0.020] |

Excluding refusals narrows both agents’ leads on dev and held-out, but only the
held-out H − G interval moves across zero (H − J stays just below it), and external is unchanged.

J − G on all questions was −0.011 [−0.067, +0.033] on dev, +0.038 [−0.031, +0.108]
on held-out and +0.210 [+0.060, +0.380] on external. In scope the differences were
−0.013 [−0.075, +0.037], +0.042 [−0.033, +0.121] and +0.210 [+0.060, +0.380].

Where G lost to H on the external set: x17 (importers' storage and transport duties) was refused by the guard in all 5 runs. On x10 (when sandboxes must be operational) the planner searched "Article 113 … sandboxes", the Omnibus amendment of Article 57 was never retrieved, and in 4 runs the answer gave the unamended 2 August 2026 (in the fifth the guard refused the question). Plain RAG searched with the question itself and found the amendment. x15 and x20 lost required facts in the agent's shorter answers. In the other direction, x14 (a date) was right in all agent runs via the deadline calculator and wrong in all plain-RAG runs.

Routing simulation (no new runs): for each recorded answer of G whose plan was a single search with no tool, the plain-RAG answer of the same round was substituted. Fully correct over all 450 answers fell from 367 to 361. External rose from 67 to 78 of 100, dev fell from 89 to 85 of 90 and held-out fell from 211 to 198 of 260. Lost held-out questions included h07, h08, h17, h19 and h37, single-search plans that still needed amendment linking, evidence completion or the verifier. Routing on plan shape was therefore not built.

Fixes in J, each behind a setting for ablation:

* `GUARD_ACT_TERMS`: the guard's refusal is overridden when the question names an AI Act role or procedure (importer, deployer, distributor, authorised representative, notified body, conformity assessment, CE marking, GPAI, regulatory sandbox, the regulation numbers). "AI system" and "AI" alone are not on the list, so "How do I deploy an AI system on Kubernetes?" is still refused. The guard prompt also names operators' practical duties (storage, transport, records).
* `QUESTION_SEARCH`: on the first plan, a search with the user's question is added when the plan has fewer than 4 subtasks and does not already contain it. Replans are unchanged.

Result: external rose from 13.4 to 17.6 (x10, x15, x17 and x20 flipped to mostly correct), with dev and held-out unchanged within noise. Both fixes were derived from external failures, so the external gain is partly in-sample, and the external set is no longer independent for later work. The held-out set (J − G +0.038) informed the step 7 floor decision but played no part in designing these two fixes. Cost: on held-out about 0.55 more LLM calls per question and 5 s more at the median. Invalid citations on held-out moved from 1.7% to 4.6% under the 2026-12-14 checker (3.8% to 6.7% as first reported), within the range of the step 7 arms (2.9–9.2%, older checker).

Conclusion: on fines, dates, amendments and multi-part questions, the agent beats plain RAG and states no unsourced figures (plain RAG does so in about one answer in six), while on simple single-article lookups plain RAG is about as accurate and 7–9 times faster (added 23 December: the agent ran 8 questions at once and plain RAG one at a time, so this ratio is overstated). Result files: `eval/results/*-ab-{g,h,j}-free-text-r{1..5}.json`.

## Amendment selection, calculator routing and scoring (12 December 2026)

* **A.** The writer now gets retrieved Omnibus changes before the selector spends
  space on the affected base text. When one search finds a lead-in and another
  finds the full amendment, the selector adds the missing continuation once.
  A question asking whether a system is high-risk leaves the general date unchanged.
  The term “general-purpose” still permits a specific high-risk deadline.
* **B.** Plan validation checks for a misleading, incomplete or incorrect reply
  to a notified body or national competent authority's request under Article 99(5).
  Paragraphs 4 and 5 share one passage. A citation in a draft cannot establish
  which applies. A successful single-fine replan replaces the earlier calculation
  in the results used by the writer, verifier and scorer.
* **C.** Fact, forbidden-pattern and cap checks ignore emphasis, backticks and
  whitespace differences. We ran `eval/run_eval.py rescore` on all 222 saved answer
  runs and `eval/aggregate_runs.py` with explicit `*.rescored.json` patterns. The
  refreshed tables also reflect earlier rubric and lettered-citation fixes.
  Replaying the saved evidence settings and amendment policy left all 222 run
  summaries unchanged from the first Markdown rescore.

**Fixes A and B came from held-out failures (h01 and h44). Held-out results after
these fixes are partly in-sample.** The numbers above score existing answers.
Measuring the effect of A and B requires a new generation run.

## 2026-12-12 evening: fixes 3, 4 and 7 measured on an H200 with vLLM

**Setup.** One RunPod H200 SXM (Secure Cloud, USD 5.29 an hour) running vLLM 0.35.0 with
`Qwen/Qwen3.5-9B` in BF16, 32 parallel requests from the Mac. Five rounds, free text, on the
dev, held-out and external sets. Arms ran interleaved within each round (`scripts/ab_run.sh`,
`PREFIX=h200`):

* **P**: main just before fixes 3, 4 and 7 (9a4d639) plus the vLLM client, from the worktree
  `../pwc-rag-pre347` (branch `pre347-vllm`, not for merging).
* **G**: current main with fixes 3, 4 and 7.
* **H**: plain RAG on current main.

All 45 runs were rescored with the current scorer, so P and G are scored alike. These numbers
are not comparable with the earlier Ollama (GGUF Q4_K_M) results: the engine and the weights
differ. With vLLM at temperature 0, the five rounds varied little.

**Results** (fully correct of the in-scope questions, mean of 5 rounds):

| Set | P (before) | G (with fixes) | H (plain RAG) |
|---|---|---|---|
| Dev (of 16) | 15.8 | 16.0 | 8.0 |
| Held-out (of 48) | 41.4 | 42.6 | 39.0 |
| External (of 20) | 19.0 | 18.0 | 17.0 |

Paired bootstrap, G minus P, in-scope questions:

* Dev: −0.050, 95% CI [−0.188, +0.037]. One question flipped to failing (q10).
* Held-out: +0.025, 95% CI [−0.025, +0.075]. Three flipped to passing (h18, h31, h44).
* External: −0.050, 95% CI [−0.150, 0.000]. One flipped to failing (x20).

After the q10 rubric repair below, dev reads P 15.8, G 16.0, H 8.0, and G minus P on dev is
+0.012, 95% CI [0.000, +0.037], with no question flipped. The table above already shows the
repaired figures; the CIs listed here for dev are the ones from before the repair.

None of these differences is significant. h44 is one of the two held-out questions the fixes
were written for, so the held-out gain is partly in-sample.

**The two losses.** Both follow from fix 3: keeping Omnibus amendments next to the provision
they amend changes which passages fit in the evidence budget, and the answer wording changes
with it.

* q10 (credit scoring), now repaired (see the next entry): G's answer is correct but adds the Article 6(3) derogation in the words
  "shall not be considered high-risk", which the rubric's forbidden pattern
  `\bnot\b[^.]{0,40}high[- ]risk` catches. P's evidence also held Articles 27 and 71; G's did not.
* x20 (when to run risk management): both arms call the deadline tool; G's answer says the
  process is "regularly reviewed" but not "updated", so it misses that rubric fact.
  G's evidence swapped Article 16 for the Omnibus amendment to Article 17.

**Throughput.** On the held-out set the agent averaged 410–520 output tokens a second
(5,800–7,300 prompt tokens a second) over the whole run, 42–56 s for 52 questions. Earlier
Ollama runs on an RTX 4090 with 8 slots reached 70–115 output tokens a second; the journal's
L40S figure is about 120. These are whole-run averages that include retrieval on the Mac.
Plain RAG took about 95 s per held-out run despite a 1.7 s median answer time, so the
Mac-side retrieval, not the GPU, limited it.

**Cost and incidents.** Balance went from USD 37.63 to 34.96, so about USD 2.7 (it can still
move as billing settles). The first attempt wrote its G result under the name of a committed
Ollama run (`agent-ab-g-free-text-r1.json`). It was stopped, the file restored from git, and
`ab_run.sh` gained `PREFIX` so batches get their own names.

## 2026-12-12 evening: q10 rubric repaired (found by looking at a failure)

**What changed.** q10 asks whether an AI system that evaluates the creditworthiness of natural
persons is high-risk. Its forbidden pattern `\bnot\b[^.]{0,40}high[- ]risk` was meant to catch
answers that deny the classification. It also caught two correct statements of law: the
Article 6(3) derogation ("an Annex III system is not considered high-risk if/only if it does
not pose a significant risk ...") and the Recital 58 carve-out ("AI systems for detecting
financial fraud or for prudential purposes should not be considered high-risk"). A more
complete answer therefore failed.

The new pattern still forbids a "not ... high-risk" denial, except when the sentence mentions
fraud or prudential purposes before the "not", or when "high-risk" is followed by "if",
"only if" or "where". "Not automatically categorised as high-risk unless ..." is still caught.

**How it was found, and why that matters.** We found the problem because G lost q10 in the
H200 batch above: the pattern was changed after seeing a result. We accept the repair for
three reasons. Every flip it causes is to a legally correct exception, checked by hand over all
saved q10 answers. It applies to every saved run of every arm, so plain RAG gains too. And q10
is in the dev set, which already informs development, so held-out and external are untouched.

**Effect** (all saved runs rescored; only dev numbers moved):

| Batch | Arm | Dev fully correct (of 16), before → after |
|---|---|---|
| Step 8, Ollama | G / J | 15.8 / 15.6, unchanged |
| Step 8, Ollama | H (plain RAG) | 8.2 → 8.6 |
| H200, vLLM | P / G / H | 15.8 / 15.0 / 7.0 → 15.8 / 16.0 / 8.0 |

Step 8 dev CIs, all / in scope: H − G −0.511 [−0.744, −0.289] / −0.450 [−0.688, −0.213];
H − J −0.500 [−0.722, −0.278] / −0.438 [−0.662, −0.212] (before: −0.533 / −0.475 and
−0.522 / −0.463). The step 8 tables above and in [RESULTS.md](RESULTS.md) show the repaired values. Older
single-run dev results recorded earlier in this journal (for example `agent-final`,
`agent-quotes`, `agent-none-fix`) keep the figures they were reported with; their rescored
files now also pass q10.

## 2026-12-14: stricter citation checker; citation fixes measured on an H200

**Why the checker changed.** Most invalid citations in the first H200 batch were valid
citations the checker could not read: lists ("Article 27(1)(a), (b)", "52(2) and (3)"),
ranges ("(a)-(g)") and spelled-out paragraphs ("Article 100, paragraph 4", "para. 10"). The
checker now reads these forms. A citation is valid only if every member appears as a
line-start marker under the cited parent, within one contiguous passage the writer saw.
Markers from separate passages, different articles in one Omnibus amendment, or an amendment
instruction and its quoted replacement text are not pooled. Subparagraph and "last sentence"
qualifiers are checked against the text; when the visible passage cannot settle them, the
citation counts as invalid. One known conservative case: "last sentence" of an article shown
whole is rejected.

The change went through four review rounds (Neon once, Astra three times; fixes by Astra,
then Neon). Most findings were cases the first version accepted wrongly, so the final checker
is stricter than the first fix, not just more lenient than the old one.

**Parser fix found on the way.** Roman numerals v, x and xiii–xx were read as letters, so
Articles 13(3)(b)(v)–(vii), 59(1)(a)(v), 66 and 68 carried wrong references in five chunks.
Chunk text and ids are unchanged (pinned by `tests/test_parse.py`). The live index needs a
re-ingest to pick up the corrected metadata; the evals below used the existing index.

**Runtime changes** in the same commit: successful calculator results stay ahead of later
searches in the evidence, and the writer is told not to cite paragraph markers that are not
in the passage or calculators that are not in the evidence.

**Effect on saved runs.** All saved runs were rescored. Fully correct counts did not change in
any batch. Invalid-citation rates on held-out (answers with at least one invalid citation):

| Batch | Arm | Before → after |
|---|---|---|
| Step 8, Ollama | G / J / H | 3.8 / 6.7 / 7.5% → 1.7 / 4.6 / 9.2% |
| H200 (12 Dec) | P / G / H | 6.2 / 7.5 / 10.0% → 2.1 / 0.8 / 4.2% |

Plain RAG rose on step 8 because the stricter scope rules now reject some of its citations
that the old checker passed. Older tables earlier in this journal keep the checker they were
reported with; ² marks a figure restated with the current checker.

**H200 batch, 14 Dec.** Same setup as 12 Dec (H200 SXM, vLLM 0.35.0, Qwen3.5-9B BF16, 32
parallel requests, 5 rounds, free text). Arms: **K** = main before the citation fixes
(`bf8fe02`, worktree `../pwc-rag-precit`), **G** = with them (`3a6a909`), **H** = plain RAG
with the new writer prompt. Scored with the final checker. (Added 23 December: the saved runs
started on the evening of 12 December, about an hour after the batch above; 14 December is
when they were scored and written up. The plain-RAG arm ran one question at a time.)

| Set | K | G | H |
|---|---|---|---|
| Dev (of 16) | 15.8 | 15.8 | 8.0 |
| Held-out (of 48) | 43.2 | 42.6 | 35.6 |
| External (of 20) | 18.0 | 19.0 | 17.0 |
| Held-out invalid citations | 1.2% | 2.5% | 4.2% |
| External invalid citations | 8.0% | 20.0% | 15.0% |

G minus K, in scope: dev 0.000; held-out −0.012, 95% CI [−0.046, +0.017], no question flipped;
external +0.050, 95% CI [0.000, +0.150], x20 flipped to passing. The runtime changes made no
measurable difference to correctness.

External invalid citations for G come from four questions, x11, x12, x13 and x19, in all five
rounds (20 of 100 answers). x12 and x19 also fail in K. x11 and x13 are new: under the new
prompt the model writes "Article 100, point 4" for a paragraph, which the checker rightly
rejects. This is a side effect of the prompt rule and worth fixing in the prompt (say
"paragraph" for numbered paragraphs). (Corrected on 23 December: this paragraph first named
x11 only.)

Plain RAG on held-out fell from 39.0 (first batch) to 35.6. The two batches ran on different pods,
and the CI of the paired difference includes zero (+0.071, 95% CI [−0.017, +0.163]), so this
is a warning sign about the new prompt for plain RAG, not an established loss.

**Cost.** About USD 3 for this batch. Total RunPod spend is about USD 17.7 of the USD 25 cap.

## 2026-12-14: first run on the Claude-written questions (H200)

The 151 reviewed questions in `eval/generated/` (see its README) were split by
`eval/generated/split.py` into `claude-dev.yaml` (77, for tuning and reading failures) and
`claude-locked.yaml` (74, run only to report). This is the first measurement on questions
nothing in the system was tuned on, and the sets are three times the size of held-out.

**Setup.** H200 SXM, vLLM 0.35.0, Qwen3.5-9B BF16, 32 parallel requests, 3 rounds, free text.
Arms: **G** = the agent at `32ddac8`, **H** = plain RAG. Results:
`eval/results/{agent,baseline}-claude-{dev,locked}-h200d-*`.

| Metric | Dev G | Dev H | Locked G | Locked H |
|---|---|---|---|---|
| Fully correct, in scope | 48.3 of 72 | 25.7 of 72 | 44.0 of 70 | 23.0 of 70 |
| Facts coverage | 0.850 | 0.635 | 0.806 | 0.569 |
| Contradictions | 1.4% | 4.6% | 0.0% | 1.4% |
| Invalid citations | 6.0% | 5.1% | 12.4% | 3.3% |
| Answers with unsourced figures | 0.5% | 23.6% | 0.5% | 21.9% |
| Verifier give-ups | 23% | – | 35% | – |
| p50 latency | 25.6 s | 2.2 s | 29.2 s | 2.2 s |

Paired difference H − G, in scope: dev −0.315, 95% CI [−0.454, −0.171]; locked −0.300, 95% CI
[−0.429, −0.167]. Including the out-of-scope questions: dev −0.359, locked −0.324. On the
hand-written held-out set the agent's lead over plain RAG was about 7 points of 48 and its CI
touched zero; on these questions it is about 30 points of 100, and clearly not zero.

Round-to-round spread stayed small (at most 3 questions on locked G, 1 elsewhere), so 3 rounds
were enough.

**What this does not show.** The questions were written by Claude and reviewed by two other
models, not by a lawyer; seven are known to let some wrong answers pass (listed in the
generated README). The scorer is keyword-based. Plain RAG wins two locked questions outright
(g208, g332), which are worth reading.

**Leads for the dev half.** Verifier give-ups are high (23% dev, 35% locked) against the
hand-written sets, and the agent's invalid-citation rate on locked (12.4%) is well above plain
RAG's. Both are for reading on the dev half, not on locked.

**Cost.** About USD 2.5 (balance 31.51 → 29.06, ~25 min of pod time). Total RunPod spend is
about USD 20 of the USD 25 cap.

## 2026-12-18: a much larger model (Qwen3.8-Flash-Next) served by Strata

**Question.** Does a much larger model improve answers, with the agent and plain RAG unchanged?

**Setup.** `scripts/runpod.sh` gained `BACKEND=strata` (commit `90ed667`): the Strata engine's Docker
image (`ghcr.io/niko1221/strata:0.2.33-cuda13`) on an RTX PRO 6000 Blackwell (96 GB, USD 2.69/h),
serving Qwen3.8-Flash-Next in ISTA-DASLab's IQ3_XXS quantisation (served as
`qwen3.8-flash-next-iq3_xxs`), thinking off, 8 parallel requests. The ~76 GB download and load took
about 8 minutes. One round, free text, arms G (agent at `32ddac8`) and H (plain RAG). Results:
`eval/results/*strata1*`. The comparison is with the 9B model (Qwen3.5-9B BF16, vLLM on an H200):
5 rounds on dev, held-out and external (`h200c`), 3 on the Claude-written halves (`h200d`).

Strata's JSON output is schema prompting plus server validation, not grammar-constrained decoding
as in vLLM; no run had an invalid LLM output.

| Set | Flash agent | 9B agent | Flash plain RAG | 9B plain RAG |
|---|---|---|---|---|
| Dev (of 16) | 16 | 15.8 | 8 | 8.0 |
| Held-out (of 48) | 45 | 42.6 | 37 | 35.6 |
| External (of 20) | 19 | 19.0 | 16 | 17.0 |
| Claude dev (of 72) | 55 | 48.3 | 28 | 25.7 |
| Claude locked (of 70) | **59** | 44.0 | 26 | 23.0 |

| Agent metric (Claude locked) | Flash | 9B |
|---|---|---|
| Facts coverage | 0.915 | 0.806 |
| Invalid citations | 1.4% | 12.4% |
| Verifier give-ups | 8.6% | 34.8% |
| Output tokens per question | 537 | 662 |
| p50 latency | 25.3 s | 29.2 s |

Paired difference, agent, 9B minus Flash, in scope: locked −0.214, 95% CI [−0.333, −0.095];
dev −0.093 [−0.194, +0.005]; held-out −0.050 [−0.129, +0.025]; external 0. Plain RAG gains little
from the larger model (locked −0.043 [−0.114, +0.014]; held-out −0.029 [−0.125, +0.067]).

**Reading.** The larger model helps the agent much more than it helps plain RAG. Most of the gain
shows up where the 9B agent was weakest: the verifier gives up far less often (35% to 9% on
locked) and invalid citations fall from 12% to 1%. On the hand-written sets the 9B agent was
already near the ceiling, so the difference there is small and not significant.

**Caveats.** One round of Flash against 3 to 5 of 9B, on different hardware and a different
serving engine; a 2-3 bit quantisation of the large model; the Claude-written questions carry the
limits listed in `eval/generated/README.md`. Latency is not comparable across the two setups (8
parallel requests on an RTX PRO 6000 against 32 on an H200); per answer it came out about the same.

**Also tried, not adopted: laya as the scope guard.** laya-mlx (an open "decision model", Apache 2.0)
was tested zero-shot on the Mac as a replacement for the LLM guard, on all 241 labelled questions.
Best variant: 93.8% accuracy, letting 10 of 15 out-of-scope questions through; the current guard is
wrong on 3 of 2,253 agent answers (one question, g249) and costs a median 0.6 s of an 18 s answer.
Not worth pursuing; nothing was added to the project.

**Cost.** About USD 1.3 for this batch, including a first pod stopped during its download. Total
RunPod spend is about USD 21.6 of the USD 25 cap (the balance updates late).

**Decision (2026-12-18).** The assignment asks for a system that runs locally, so the reference
stays the Qwen3.5-9B agent, which runs on the Mac mini or a 24 GB GPU. Flash-Next needs 50 to 60 GB
of GPU or unified memory; this result is recorded as the upgrade path for a deployment that has
that hardware, not as the shipped configuration.

## 2026-12-18: Claude Sonnet 5.5 through the Claude Code CLI, dev set (reference only)

**Why.** To see how a hosted frontier model does in the same graph, without buying API credits.
A new backend, `LLM_BACKEND=claude-cli`, sends each model call through the local Claude Code CLI
(`claude -p`), billed to the user's Claude subscription. Our own prompt replaces Claude Code's
system prompt; tools, MCP servers, skills and settings files are switched off, and it runs in an
empty folder. Structured calls use `--json-schema` (Pydantic's `discriminator` keyword is removed,
because the CLI's strict check rejects it). Model `sonnet` (Claude Sonnet 5.5), effort `low`.
Retrieval, prompts and scoring are unchanged. Not a shipped configuration: the brief requires a
local model.

**Run.** Dev set (18 questions: 16 in scope, 2 to refuse), one round, free text, 4 questions at a
time; the plain-RAG baseline with the same model. Files `*-cli-sonnet-r1.json`.

| Dev set, 16 in scope | Agent | Plain RAG |
|---|---|---|
| Sonnet 5.5, 1 round | 15 | 7 |
| Qwen3.5-9B, H200, mean of 5 rounds (`h200c`) | 15.8 | 8.0 |

- Both out-of-scope questions were refused. No errors, no unsourced figures, no invalid citations.
- The one agent miss, q10, is a rubric false positive: a forbidden-phrase pattern caught a correct
  sentence ("a provider who considers an Annex III system not high-risk must document the
  assessment", Article 6(4)). The rubric was not changed after the run.
- 76 model calls for the agent and 18 for plain RAG; about 281,000 input and 32,000 output tokens.
- Median 16.8 s per agent answer. That includes starting a CLI process for every call, so it is
  not comparable with the served models.

**Reading.** On the dev set Sonnet and the 9B model score the same within one question: the
9B agent is already at the ceiling there, and the set was used for tuning. Plain RAG stays at about
half with either model, so the agent's lead comes from the graph, not only from the model. A
real comparison needs the held-out and external sets (not written by Claude, so free of
self-preference).

**Held-out set, same day.** One round, agent and plain RAG; the external set was stopped at
the start to save subscription usage and is not reported.

| Held-out, 48 in scope | Agent | Plain RAG |
|---|---|---|
| Sonnet 5.5, 1 round | 44 | 35 |
| Qwen3.5-9B, H200, 5 rounds (`h200c`, rescored) | 42.6 (41-44) | 35.6 (35-38) |

No errors and no invalid citations in either arm. Unsourced figures: none in the agent's answers
and 7 in plain RAG's. Median 17.8 s for an agent answer and 5.3 s for plain RAG, with CLI start-up
included. **Reading:** the Sonnet agent matches the best of the 9B agent's five rounds, and plain
RAG scores the same with both models. On these questions the local 9B agent is not measurably
worse than a hosted frontier model in the same graph. The reference stays the local 9B agent.

## 2026-12-18: cross-reference fallback tried and dropped (no LLM run)

**Question.** Neon (Gemini 4) was asked whether a legal knowledge graph would help. Its answer
was not to build one: the document tree, amendment links, enumerations and the fine and deadline
tables are already deterministic code. The one gap it named was small: a retrieved passage says
"as referred to in Article X" but Article X is never fetched, or the answer hinges on a term
defined in Article 3 whose definition is not in the evidence. It suggested a capped, deterministic
fallback and an offline gate before any LLM run: adopt only if writer recall goes up with no
deciding passage pushed out of the budget.

**What was built** (Codex, branch `xref-fallback`, not merged): at most two extra passages, after
all other completion, only in spare evidence budget; outbound AI Act references from the passages
the writer sees, then Article 3 definitions of terms in the question. Off by default.

**Offline gate** (`eval/plan_replay.py`, saved planner plans, no LLM):

| Floor | Set | Writer recall off → on | kchars off → on | Plans with an addition |
|---|---|---|---|---|
| 1.0 | Dev | 0.873 → 0.873 | 5.7 → 6.6 | 113/194 |
| 1.0 | Held-out | 0.682 → 0.682 | 3.8 → 5.2 | 39/48 |
| -2 | Dev | 0.897 → 0.897 | 6.2 → 6.9 | 102/194 |
| -2 | Held-out | 0.776 → 0.776 | 4.8 → 5.8 | 34/48 |

Not one question's recall changed. The fallback fired in most plans, made the evidence 16-37%
longer, and never fetched a gold passage: the passages the writer misses are not the ones the
retrieved text points to.

**Review.** Neon reviewed the diff and found real bugs, which also explain the high fire rate:
cross-referenced provisions were added without the Omnibus points that amend them, and term
matching hit common words inside compounds ("risk" in "high-risk"). The gate cannot see a benefit
from definitions, because the gold annotation lists only deciding passages; it also cannot see the
harm of a longer prompt to the 9B model.

**Decision.** Dropped, no LLM eval. Recall did not move, the prompt grew, and fixing the bugs would
not change which passages are missing. A narrow Article 3 definition fallback is worth revisiting
only if error analysis shows wrong answers caused by a missing definition.
