# Evaluation journal: how the eval drove the design

Every change after the first working version was made because an evaluation run showed
a specific failure. This journal records each run in order: when it ran, what code it
ran against, what it measured, what we read from it, and what we changed next.

* **Set-up for all runs:** Apple M6 Mac mini (16 GB), Ollama 0.40 (MLX runner, 1 slot),
  `qwen3.5:9b` with thinking off and temperature 0, embedded Qdrant, as-of date frozen
  to 2026-12-08. Questions run one after another (no concurrency).
* **Questions:** `eval/questions.yaml`, 18 questions: 16 in scope (lookups,
  multi-part, fines, deadlines, Omnibus-specific, one with missing facts) and 2 out of scope.
* **Metrics:** see `eval/run_eval.py`. "Fully correct" means every required fact group
  appears in the answer. Fact matching is tolerant of formats: `€60 million` = `EUR
  60,000,000`, `2 Dec 2027` = `2 December 2027`.
* **Raw results:** each run's per-question rows, answers and full node traces are in
  `eval/results/<run>.json`. Reproduce any table with
  `uv run python eval/compare.py <run> <run> ...`.

All times are CET on 8 December 2026.

---

## Run 0: retrieval ablation (node level, no LLM)
**09:57** · `eval/results/retrieval.json` · `run_eval.py retrieval`

The raw question goes to each retriever; we check whether the gold provisions appear
in the top 5. The candidate budget (20) and the cut-off (5) are the same for every variant.

| retriever | recall@5 | MRR |
|---|---|---|
| dense (bge-small) | 0.72 | 0.52 |
| sparse (BM25) | 0.75 | 0.53 |
| hybrid (RRF) | 0.72 | **0.62** |
| hybrid + cross-encoder rerank (+ amendment links) | **0.78** | 0.58 |

**Reading.** Neither single retriever wins. RRF puts the right provision first more
often (MRR), and reranking plus amendment linking finds more of the gold provisions
(recall). The two are complementary, so the pipeline keeps both. Recall@5 below 0.8
on *raw* questions is also why the planner rewrites each sub-question into a focused
query rather than searching with the user's text.

**Decision.** Keep hybrid → rerank → link. Grade the agent on its own planned queries
in the next runs.

---

## Run 1: first end-to-end agent run
**09:57–10:06** (8.2 min) · `agent-llm` · commit `7c8d242` (first working version)

| fully correct | facts | guard | evidence recall | tool sel. P/R | tool args | verifier accept | LLM calls/q | p50 | max |
|---|---|---|---|---|---|---|---|---|---|
| 62% | 68% | 89% | 0.62 | 0.78 / 0.81 | 0.50 | 71% | 5.8 | 19.9 s | 60.0 s |

**Failures, by cause:**
1. **2 crashes (q11, q16):** the verifier's and planner's JSON was cut off at the
   400-token output cap (`EOF while parsing`). One crash also made the guard metric
   look wrong.
2. **Wrong or missing deadline tool (q06, q08, q14):** the planner saw only bare enum
   names (`gpai_models_legacy`) and chose `high_risk_legacy_public_authorities` for an
   Annex I question, or no tool at all.
3. **Retrieval drift (q02, q05):** the planner appended "EU AI Act 2026 Digital Omnibus"
   to queries, so retrieval returned the Omnibus amendment to Art. 5 instead of Art. 5
   itself. On q05 it invented "Annex II" and the answer cited **Art. 100** (fines on EU
   institutions) as the rule for companies.
4. **Repair leaking (q06):** the repaired answer said "(Note: the claim … is unsupported)".

**Changes (10:06–10:07):**
* Structured output cap raised from 400 to 1024 tokens. One retry on malformed JSON,
  then a safe fallback per node: the guard lets the question through, the planner does
  one search, the grader keeps all passages, the verifier falls back to its code checks.
* The planner prompt lists each deadline category with a one-line description, plus
  a short map of key provisions (fines → Art. 99, GPAI fines → Art. 101, dates →
  Art. 113, transitional rules → Art. 111…). It is told not to add years or "Omnibus"
  to queries.
* **Bidirectional amendment linking:** a retrieved Omnibus point now also pulls in the
  start of the provision it amends.
* The repair prompt forbids mentioning the fact check.

---

## Run 2: after the planner and robustness fixes
**10:07–10:15** (8.6 min) · `agent-v2`

| fully correct | facts | guard | evidence recall | tool sel. P/R | tool args | verifier accept | LLM calls/q | p50 | max |
|---|---|---|---|---|---|---|---|---|---|
| 81% | 90% | 100% | 0.88 | 1.00 / 1.00 | 1.00 | **62%** | 8.4 | 22.1 s | 66.8 s |

**Reading.** Tool selection and arguments are now perfect, there are no crashes, and
evidence recall rose from 0.62 to 0.88. But the verifier rejected the first answer in
6 of 16 cases, and every corrective loop costs about 20 s and 3–5 LLM calls. Reading the
rejections:
* 3 were **false alarms from citation format.** The model writes
  `[deadline_calculator, AI Act Article 99]` (two labels in one bracket) or `[AI Act
  Article 26(2)]` (a paragraph of a valid label). The exact-match check called these
  invalid.
* 1 flagged a **premise from the question** ("an SME with €40m turnover") as unsupported.
* 2 were real (the model contradicted the tool's date, or over-generalised).

**Changes (10:15–10:16):**
* Citation parsing splits multi-label brackets and accepts paragraph-level refinements
  of a valid label (`citation_valid`), with a unit test.
* The verifier now sees the question and treats facts stated there as premises.
* Each eval row stores the full node trace, for calibration.

---

## Run 3: after the verifier fixes
**10:16–10:23** (6.4 min) · `agent-v3`

| fully correct | facts | guard | evidence recall | tool sel. P/R | tool args | verifier accept | LLM calls/q | p50 | max |
|---|---|---|---|---|---|---|---|---|---|
| 81% | 90% | 100% | 0.78 | 1.00 / 1.00 | 1.00 | **94%** | 6.2 | 17.2 s | 65.9 s |

**Reading.** First-pass acceptance went from 62% to 94% with no loss in quality. LLM
calls fell from 8.4 to 6.2 per question and p50 from 22 to 17 s. The per-node trace
of the slowest question (q01, 66 s) showed where the time goes:

| step | output tokens | time |
|---|---|---|
| guard | 85 (mostly a free-text "reason") | 2.4 s |
| planner | 230 | 6.3 s |
| **re-planner** | **738** (every optional field written as `null`, plus a long rationale) | **22.0 s** |
| synthesizer | 298–386 | 9.7–10.4 s |
| grade × 4, rewrite × 1 | 11–26 each | 1.6–3.2 s each |

Prefill is under 1 s even at 2,500 prompt tokens. **Decode, at about 35 tok/s, is almost
the entire latency.** Output tokens are the lever, not prompt size.

**Calibration (10:23, `eval/calibrate_grading.py`).** Could the cross-encoder's score
replace the LLM grader, saving one call per search? We paired 145 reranked passages
with the LLM's grade. Even at score ≥ 5, only 76% of passages are ones the LLM kept,
and agreement on the runs that would skip the LLM is about 0.55. The planned "adaptive"
shortcut would silently change the evidence, so it was dropped. The real question is
which judge gives better *answers*, so the next run tests that end to end.

---

## Run 4: ablation with LLM grading turned off
**10:31–10:39** (7.5 min) · `agent-grade-off` · same code as Run 3, `GRADE_MODE=off`

| fully correct | facts | guard | evidence recall | tool sel. P/R | tool args | verifier accept | LLM calls/q | p50 | max |
|---|---|---|---|---|---|---|---|---|---|
| **94%** | **98%** | 100% | 0.81 | 1.00 / 1.00 | 1.00 | 94% | **4.3** | 18.4 s | 63.1 s |

**Reading.** Answers got *better* without the LLM grader (13/16 → 15/16 fully correct)
and took 30% fewer LLM calls. On 16 questions that's two questions, too small to claim
the grader is harmful. But there is no evidence that it earns its cost. The traces show
how it hurts: it drops passages that turn out to matter (q09 lost the "inform" sentence
of Art. 50), and when it is strict it triggers rewrite loops.

**Changes (10:39):**
* **`GRADE_MODE=reranker` (new default).** The grade node keeps passages with
  cross-encoder logit ≥ 1.0, plus the amendments of kept provisions. Below 2 relevant,
  the LLM rewrites the query once. The threshold comes from the calibration data: it
  keeps 86% of passages and would trigger a rewrite in about 7% of searches. The
  corrective loop stays live but rarely costs an LLM call. `GRADE_MODE=llm` remains
  available.
* **Token diet:** the planner emits a discriminated union (`SearchStep | FineStep |
  DeadlineStep`) instead of one flat object with null fields. The free-text guard
  "reason" and plan "rationale" were removed, since nothing downstream used them.
  (Setting a `maxLength` in the JSON schema was tried first. Ollama's MLX runner does
  not enforce it; it truncates the JSON instead, and the call fails.)

---

## Run 5: final configuration
**10:39–10:45** (5.2 min) · `agent-final` · reranker grading + token diet

| fully correct | facts | guard | evidence recall | citation recall | tool sel. P/R | tool args | verifier accept | LLM calls/q | output tok/q | p50 | max |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **94%** | **98%** | 100% | **0.94** | **0.84** | 0.94 / 1.00 | 1.00 | 81% | 4.7 | **406** (was 641) | **14.3 s** | **40.9 s** |

## Runs 6 and 7: controls
**10:45–10:47** `baseline` · **10:47–10:52** `agent-final-llmgrade`

To show what the agentic parts and the grading choice contribute, the same 18 questions
were run against two controls:
* **Single-shot RAG** (`baseline`): the same retriever, reranker, synthesis prompt and
  model, but no guard, planner, tools or verifier.
* **The final agent with `GRADE_MODE=llm`** (`agent-final-llmgrade`).

| | single-shot RAG | agent, LLM grading | **agent, final** |
|---|---|---|---|
| questions fully correct | 50% | 75% | **94%** |
| required facts covered | 62% | 86% | **98%** |
| out-of-scope questions refused | 0 / 2 | 2 / 2 | **2 / 2** |
| gold provisions in evidence | 0.72 | 0.75 | **0.94** |
| gold provisions cited | 0.72 | 0.62 | **0.84** |
| answers with invalid citations | 0% | 0% | 0% |
| LLM calls / question | 1.0 | 6.2 | 4.7 |
| latency p50 / max | 7.0 s / 13.4 s | 15.0 s / 45.4 s | 14.3 s / 40.9 s |

**Reading.**
* **Single-shot RAG** fails on exactly the questions the agent was designed for. On the
  fine questions it scored 0. On q03 it *invented* a 10% rate and applied "whichever is
  higher" to an SME, giving €35M instead of €2.8M. On q04 it found no amount at all.
  It missed the Omnibus dates: q06 gives no Annex I date, and q14 gives the general
  2 Aug 2026 date instead of 2 Dec 2026. It has no scope check, so it searched the AI Act
  for the pizza question. It is about 2× faster.
* **LLM grading** confirms Run 4 on the final code. It costs 1.5 more LLM calls per
  question and loses 3 questions.

## What the journal shows

| | Run 1 | Run 5 (final) | change |
|---|---|---|---|
| fully correct | 62% | 94% | +32 pts |
| tool arguments exact | 50% | 100% | +50 pts |
| gold provisions in evidence | 0.62 | 0.94 | +0.32 |
| crashes | 2 | 0 | |
| output tokens / question | 641 | 406 | −37% |
| p50 / max latency | 19.9 s / 60.0 s | 14.3 s / 40.9 s | −28% / −32% |

Three methodological lessons:
1. **Read the failures, not just the score.** The worst failures had boring causes:
   a token cap, a citation regex, an enum without descriptions. Each one showed up
   only in the per-question answers and traces.
2. **Calibrate a component against end-to-end quality, not against another component.**
   The reranker disagreed with the LLM grader, which looked like a reason to keep the
   grader. The ablation showed the grader was the weaker judge.
3. **Measure latency per node and per token before optimising.** The trace showed that
   decode tokens, not prompts, retrieval or the number of nodes, set the latency. That
   pointed straight at the token diet.

## Known remaining failures (final run)
* **q02 (list prohibited practices):** the answer lists 4 of the 10 practices in
  Art. 5 as amended (manipulation, exploiting vulnerabilities, and the two new Omnibus
  bans) but misses "social scoring". Art. 5 is split into 4 chunks and the top 5 holds only 2 of
  them. A possible fix is sibling expansion (when one chunk of an article is relevant,
  pull in its neighbours), at the cost of more prompt tokens.
* **q03 (SME fine):** the answer and amount are correct, but the planner's search
  targeted Art. 5 (social scoring) rather than Art. 99. The fine's legal basis comes
  only from the tool output, so the gold provision Art. 99 is not in the evidence.
* **Verifier give-ups (q04, q06, q12):** the 9B verifier still flags some paraphrases.
  The answer is returned with an explicit "not verified" note rather than silently.
* **Sample size:** 16 in-scope questions with one gold annotator (the author). The
  differences between variants are directional evidence, not statistical significance.
  A larger, independently written question set is the first thing to add.
