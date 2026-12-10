# EU AI Act compliance assistant: an agentic RAG prototype

A LangGraph agent that answers compliance questions about the **EU AI Act
(Regulation (EU) 2024/1689)** *as amended by the* **Digital Omnibus on AI
(Regulation (EU) 2026/1744)**. It splits a question into subtasks, runs them in parallel
through a corrective-RAG subgraph and two deterministic legal calculators, writes an
answer with article-level citations, and fact-checks that answer before returning it.
Everything runs locally on an open-weight model (`qwen3.5:9b` via Ollama), with no paid APIs.

> Prototype for a take-home assignment. Not legal advice.

**Documentation.** The same documents are available as a website, with a one-page
mental model to start from: run the API and open http://localhost:8000/guide/, or open
`docs/site/index.html` directly (rebuild with `uv run python docs/build_site.py`).

| Document | Contents |
|---|---|
| this README | problem, architecture, design rationale, results summary, quick start |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | the system in two minutes, install and run (native / Docker / dummy), UI walkthrough (Ask, Test bench, Configuration), API, configuration, troubleshooting |
| [docs/TECHNICAL_SPEC.md](docs/TECHNICAL_SPEC.md) | components, data pipeline, state and node contracts, tools, API contract, config reference, failure handling |
| [docs/TECHNOLOGIES.md](docs/TECHNOLOGIES.md) | every technology used, alternatives considered, trade-offs taken |
| [docs/EVAL_JOURNAL.md](docs/EVAL_JOURNAL.md) | timed journal of all evaluation runs and the changes each one triggered |
| [docs/LOADTEST.md](docs/LOADTEST.md) | load-test method, latency results, bottleneck analysis, optimisations |
| [docs/DESIGN.md](docs/DESIGN.md) | the original design note and the external design review |
| [docs/REVIEW.md](docs/REVIEW.md) | final independent review of code and docs, and how each finding was handled |

---

## 1. Problem and goal

**Why it matters.** The AI Act is now being applied in stages. Prohibitions and AI
literacy apply from Feb 2025, GPAI rules from Aug 2025, and most other obligations from
Aug 2026. In July 2026 the Digital Omnibus changed it again: Annex III high-risk
deadlines moved to **2 Dec 2027**, Annex I to **2 Aug 2028**, new prohibitions were added
(non-consensual intimate deepfakes, CSAM), fines got a small mid-cap (SMC) carve-out, and
AI literacy was rewritten. Product, legal and compliance teams have to answer the same
three questions for every AI system: *does it fall in scope or a risk class, what must we
do by when, and what is the exposure?*

**User need.** A typical question mixes all three:

> "We sell a CV-screening tool. Is it high-risk, from when must we comply, and what is
> our maximum fine at €2bn turnover?"

Answering it takes a legal lookup (Art. 6 + Annex III point 4), a date that has to
reconcile the 2024 text with the 2026 amendment, and an arithmetic rule ("€15M or 3 %,
whichever is higher; lower for SMEs and, since the Omnibus, for SMCs, except for
prohibited practices"). People need a fast first answer that is **cited and checkable**.

**Why agentic RAG rather than plain RAG?**
* **One retrieval can't cover three sub-questions.** The agent plans subtasks and runs
  them in parallel.
* **Amendments sit in a different document from the text they amend.** The RAG
  subgraph joins every retrieved AI Act article to its Omnibus amendment before grading.
* **Small models are unreliable at dates and arithmetic, and their training predates
  2026.** Dates and fines come from deterministic tools, which the planner calls with
  typed arguments.
* **Legal answers must be grounded.** A verifier checks citations, tool figures and
  claim support, and either accepts the answer, re-plans to fetch missing evidence, or
  sends it back for repair.

## 2. Architecture

```
                         ┌──────────┐  out of scope   ┌────────┐
  question ───────────▶  │  guard   │ ──────────────▶ │ refuse │ ──▶ END
                         └────┬─────┘                 └────────┘
                              │ in scope
                              ▼
                         ┌──────────┐ ◀───────── replan: evidence missing ────────┐
                         │ planner  │                                             │
                         └────┬─────┘                                             │
              Send() fan-out: one run_subtask per subtask, in parallel            │
         ┌────────────────────┼─────────────────────┐                             │
         ▼                    ▼                     ▼                             │
   run_subtask          run_subtask           run_subtask                         │
   search ─▶ RAG        fine_calculator       deadline_calculator                 │
   subgraph             (Art. 99/101)         (Art. 113/111 as amended)           │
         └────────────────────┼─────────────────────┘                             │
                              ▼                                                   │
                       ┌─────────────┐ ◀──── repair: claims unsupported ────┐     │
                       │ synthesizer │                                      │     │
                       └──────┬──────┘                                      │     │
                              ▼                                             │     │
                       ┌─────────────┐ ─────────────────────────────────────┴─────┘
                       │  verifier   │ ── accept (or budget spent → caveat) ──▶ END
                       └─────────────┘

  RAG subgraph (its own compiled StateGraph, input/output schemas):
  retrieve ─▶ rerank ─▶ link_amendments ─▶ grade ──(enough relevant)──▶ END
     ▲                                       │
     └─────────── rewrite ◀──(too few, 1 retry)┘
```

| Requirement | Where |
|---|---|
| ≥5 nodes in the main workflow | `guard`, `refuse`, `planner`, `run_subtask`, `synthesizer`, `verifier` (`src/aiact/graph/main_graph.py`) |
| Autonomous decisions (conditional routing) | guard → planner/refuse; verifier → accept/replan/repair; RAG grade → rewrite/END; planner chooses tools and arguments |
| Decomposition, independent execution | planner emits 1–4 typed subtasks; `Send` fans them out to parallel `run_subtask` runs |
| State for intermediate results | `AgentState`: `plan`, `results` (reducer-merged, re-sorted by id), `verdict`, `round`, `trace` with per-node timings and LLM token stats |
| ≥2 tools, one non-retrieval | `search_ai_act` (RAG subgraph), `fine_calculator`, `deadline_calculator` (`src/aiact/tools/`) |
| Dedicated modular RAG subgraph | `src/aiact/graph/rag_subgraph.py`, compiled separately, called from `run_subtask` |
| Local open-source LLM, dummy allowed | `OllamaLLM` (qwen3.5:9b) / `DummyLLM` (`src/aiact/llm.py`), switched by `LLM_BACKEND` |
| Streamlit UI showing agent steps + RAG result | `ui/views/ask.py` (plus a Test bench and a Configuration page) |
| Dockerfile + docker-compose | `Dockerfile`, `docker-compose.yml` (qdrant, indexer, api, ui, optional ollama) |

### Design decisions

* **Plan-and-execute, not a free tool-calling loop.** A 9B model handles one structured
  decision at a time well, but often picks the wrong tool or loops in an open-ended ReAct
  loop. Every LLM decision here is a JSON-schema-constrained call (Ollama `format=`), and
  the plan is validated in code: a tool call with missing arguments becomes a search,
  duplicate subtasks are dropped, and turnover is parsed from the question as a fallback.
  Each step is a separate node, so it can be timed and evaluated on its own.
* **Deterministic legal tools.** "Whichever is higher/lower", the Omnibus SMC rule
  (Art. 99(6a) covers paragraphs 4 and 5 only), and the post-2026 dates are encoded and
  unit-tested in `tools/`. The model only chooses arguments. The verifier checks that the
  tool's figure appears unchanged in the answer.
* **Amendment-aware retrieval.** Chunks follow the legal structure: one per article or
  paragraph group, one per annex point (so `Annex III(4)` is citable), one per recital,
  and one per Omnibus amendment point, tagged with `amends=["Article 99"]`. The
  `link_amendments` node is a metadata join: when retrieval finds a provision, the
  chunks of the Omnibus points that amend it are attached (and vice versa). The
  synthesizer then sees the amending text next to the 2024 text, within a budget: at most
  4 linked passages per search, so a long amendment point can still lose a part.
  Retrieval also still has to find one of the two (see the remaining failures).
* **Relevance gate = cross-encoder, not LLM.** The RAG `grade` node keeps passages
  above a reranker threshold and only calls the LLM to *rewrite* the query when
  retrieval is weak. The evaluation showed that LLM grading cost 1.5 extra calls per
  question and gave *worse* answers (11 vs 13 of 16 fully correct). See the eval journal.
* **Hybrid retrieval + rerank.** Legal text mixes exact terms (article numbers, "Annex
  III", "deployer") with paraphrase. Dense `bge-small-en-v1.5` + BM25 sparse vectors
  are fused with RRF in Qdrant, and an `ms-marco-MiniLM-L-6-v2` cross-encoder reranks
  the top 20 down to 5. Queries that name a provision ("Article 50") also get an exact
  metadata lookup. All models are ONNX via fastembed: no PyTorch, small image.
* **Corrective loops with budgets.** RAG: 1 query rewrite. Main: 1 revision (replan
  when evidence is *missing*, repair when the wording is *unsupported*). Worst-case cost
  is bounded, which matters for the load test.
* **Verifier = code + LLM.** Code checks:
  * every cited label (and paragraph) exists in the evidence, and there is at least one
    citation
  * tool amounts and dates appear unchanged
  * any fine cap written as "EUR X or n%" is a pair the evidence states

  The LLM checks claim support. When the budget is spent, the answer goes out with an
  explicit list of unverified claims.
* **Observability built in.** A `@traced` wrapper records each node's wall time and every
  LLM call's prompt/completion tokens, prefill, decode and residual (queue + HTTP) time.
  The UI and the load-test analysis read the same trace.

### Model choice

`qwen3.5:9b` (9.7B parameters, 4-bit `nvfp4`, 7.6 GB, Apache-2.0) on Ollama's MLX runner on the host GPU (Apple M6, 16 GB).

| Option | Why not / trade-off |
|---|---|
| qwen3.5:4b / 2b | Faster (smaller decode cost per token), but expected to plan and grade multi-part legal questions less reliably; not measured here (a next step) |
| qwen3.5:27b, gemma4 27b | Better reasoning, but needs 17–20 GB, which doesn't fit next to Docker in 16 GB |
| Paid API models | Not allowed by the brief |
| LLM inside Docker | Docker on macOS has no GPU access, so the model would run on the VM's CPU (not benchmarked here; CPU decode of a 9B model is typically several times slower than Metal) |

Thinking mode is disabled (`reasoning=False`): it multiplies decode tokens, and every
call here is a narrow structured decision. Output is capped per call type (1,024 tokens
for structured calls, 700 for the answer).

## 3. Results

### Functional evaluation (18 questions, gold-labelled)

`eval/questions.yaml` has 16 in-scope questions (lookups, multi-part, fines, deadlines,
Omnibus-specific, one with missing facts) and 2 out-of-scope traps. Each has gold
provisions, expected tool calls with arguments, required facts, and checks for known
wrong statements, such as a fine cap paired with the wrong percentage (rubric v3).

For report-only evaluation, pass `--questions eval/heldout.yaml` (52 questions)
or `--questions eval/external.yaml` (20 published benchmark questions) to the agent
or baseline. Result filenames include `-heldout` or `-external`. Rescoring uses
the recorded question file unless overridden with `--questions`. Never use either set
to tune prompts or retrieval. After a rubric fix, rescore all runs on that set.
[Held-out review sheet](docs/HELDOUT_REVIEW.md) · [External review sheet](docs/EXTERNAL_REVIEW.md)

Metrics are computed per node and end to end (`eval/run_eval.py`). Run 15 used the
quote-backed writer. The table compares it with two controls on the same questions,
scored with rubric v3:

| | single-shot RAG | agent, LLM grading (Run 7) | **agent, quote-backed (Run 15)** |
|---|---|---|---|
| fully correct, rubric (of 16) | 9 | 11 | **15** |
| correct, human read of every answer (of 16) | – | – | **13** (+1 partly) |
| answers stating a figure found in no source (code check) | – ¹ | – ¹ | **0/16** |
| claims whose quote is not in the cited source (first drafts, then repaired) | – | – | 3/71 |
| fine caps tied to the wrong provision (code check) | 0 | 0 | **0** |
| contradictions found by the rubric (wrong fine-cap pairs, forbidden statements) | 0 | 2 | **0** |
| required facts covered | 73% | 86% | **97%** |
| questions needing a fine or a date, fully correct | 4/9 | 8/9 | **9/9** |
| out-of-scope refused | 0/2 | 2/2 | **2/2** |
| gold provisions shown / cited | 0.72 / 0.66 | 0.75 / 0.62 | 0.69 / 0.62 |
| tool calls correct / arguments exact | – | 9/11 / 9/10 | **10/10 / 10/10** |
| answers with invalid citations | 1/16 | 0/16 | **0/16** ¹ |
| answers returned with a "not verified" caveat | – | 2/16 | **0/16** |
| LLM calls / question | 1.0 | 6.2 | 4.1 |
| output tokens / question | – | – | 696 (Run 13 without quotes: 396) |
| latency p50 / max (sequential) | 7.3 s / 14.2 s | 15.0 s / 45.4 s | 18.7 s / 56.8 s |

The single-shot baseline is `baseline-v2` (Run 9 code). The LLM-grading column is Run 7.
¹ Runs before Run 11 saved only evidence labels, so their figures cannot be checked and
their citations are checked at label level. Runs 11–15 are checked at paragraph level.

**Grounding.** Two code checks (`aiact.grounding`), not the model's judgement:
* **Quote-backed claims** (`QUOTE_CLAIMS=true`, opt-in): the writer returns each
  statement with its source and a quote copied from it. Code checks the quote is in
  that source word for word (ignoring case, punctuation and plurals). A claim whose
  quote is not found gets one repair, then is removed. The UI shows every claim next to
  its quote. It is an option per question: the **Grounded facts** toggle on the Ask and
  Test bench pages, `"grounded": true|false` in the API, `--grounded` / `--free-text` in
  the eval. Free text is the default. Both modes check figures and citations.
  The repeated-run comparison is in the [eval journal](docs/EVAL_JOURNAL.md).
* **Figures:** every amount, percentage and date must appear in the evidence, a tool
  result or the question, under the same repair-then-remove rule.

In Runs 13–15 no final answer contained an unsourced figure or an unquoted claim. Run 11,
before the checks, shipped "turnover >€150M" (q01), and Run 13 a wrong SME rule (q16).
Quote-backing costs +76% output tokens and +4.7 s median latency; switch it off for speed.
**What it cannot catch:** a genuine quote applied outside its scope (Run 15: q02 lists an
exception as a prohibition, q05 omits that Art. 100 covers only Union institutions).

**Read the two quality rows together.** The rubric is keyword-based, so a human read of
every answer goes with it. Run 15's human read:
* **Partly correct:** q02 (one listed "prohibition" is an exception).
* **Wrong:**
  * q05 and q10: retrieval missed the deciding passage. q10 says the evidence does not
    cover it instead of guessing, but the rubric still passes q10.

Per-answer verdicts are in `eval/results/agent-quotes-2.human.json`. With 16 questions,
one run's ±1 is noise: Runs 11, 13 and 15 score 15, 14 and 15 on rubric v3, and 14, 13
and 13 on the human read. The failures have moved from invented statements to retrieval
gaps and misread context.

* **Single-shot RAG** has no scope check and no tools. In its first run it invented a
  10% fine rate. In `baseline-v2` it misses 3 of the 4 dates the Omnibus changed or
  added, and 2 of the 4 fine amounts it is asked for.
* **The agent's value** comes from decomposition plus deterministic tools: every
  question needing a fine or a date is fully correct in both agent runs. Amendment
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
[docs/EVAL_JOURNAL.md](docs/EVAL_JOURNAL.md); the review and dispositions are in
[docs/REVIEW.md](docs/REVIEW.md).

**Retrieval ablation (node level, raw questions, top 5):** dense recall 0.72 / MRR 0.52;
BM25 0.75 / 0.53; hybrid RRF 0.72 / **0.61**; hybrid + cross-encoder **0.78** / 0.58.

### Load test and bottleneck

See [docs/LOADTEST.md](docs/LOADTEST.md) for the full method, tables and charts.

350 requests in 4 runs (1 and 4 concurrent users, closed loop), 0 errors:

| run | p50 | p99 | throughput |
|---|---|---|---|
| 1 user | 15.2 s | 45.3 s | 3.09 q/min |
| 4 users | 66.2 s | 153.8 s | 3.28 q/min |
| 4 users, LLM grading | 76.3 s | 197.2 s | 2.83 q/min |
| 4 users, 2 Ollama slots | **52.5 s** | 169.8 s | **3.97 q/min** |

* **Bottleneck: the model server.** 97.5% of request time has an LLM call in flight;
  the median time outside LLM calls is 0.37 s. Decode (about 37 tok/s) is
  70% of the LLM time, and the synthesizer's ~310 output tokens are the largest item.
* **Under load it is queueing:** one Ollama slot is saturated by one user, so 4 users add
  only 6% throughput, and the time each request's LLM calls spend outside the model
  (queue + HTTP) rises from 0 to 53 call-seconds.
* **Optimisations measured:** cross-encoder grading instead of LLM grading keeps 2 LLM
  calls per request out of the queue (+16% throughput vs LLM grading, and better answers).
  Two Ollama slots give +21% throughput and −21% p50, at the cost of a longer tail.

## 4. Quick start

```bash
# native (macOS, Apple Silicon): best performance
brew install uv ollama && brew services start ollama && ollama pull qwen3.5:9b
uv sync --all-extras
uv run python -m aiact.ingest.build_index
uv run uvicorn aiact.api.server:app --port 8000 &
uv run streamlit run ui/app.py                      # http://localhost:8501

# Docker Compose (Ollama on the host; Colima or Docker Desktop)
docker compose up --build                           # UI http://localhost:8501, API :8000

# no model at all
LLM_BACKEND=dummy docker compose up --build

# tests (no model, no index needed)
uv run pytest
```

Details, the other modes, and troubleshooting: [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

## 5. Repository layout

```
src/aiact/
  config.py               settings (env vars)
  llm.py                  Ollama / dummy LLM; JSON-schema output, retry + fallback, per-call stats
  ingest/parse.py         EUR-Lex text → structure-aware, citable chunks
  ingest/build_index.py   embeddings → Qdrant (dense + BM25 sparse)
  retrieval/store.py      hybrid search, rerank, amendment join, exact lookup
  tools/fines.py          Art. 99 / 101 fine calculator (as amended)
  tools/deadlines.py      Art. 113 / 111 application dates (as amended)
  graph/state.py          state + LLM output schemas
  graph/main_graph.py     main agent graph
  graph/rag_subgraph.py   corrective-RAG subgraph
  graph/prompts.py, tracing.py, dummy_rules.py
  api/server.py           FastAPI, NDJSON streaming of node events
  evidence.py             evidence rendering and citation validation
  scoring.py              answer checks shared by the eval and the UI Test bench
  runtime_config.py       prompts + settings at runtime (GET/PUT /config)
ui/app.py, views/         Streamlit UI: Ask, Test bench, Configuration, Docs
ui/scenarios.yaml         exploratory test scenarios with expected answers
eval/                     questions.yaml, run_eval.py, compare.py, calibrate_grading.py, results/
loadtest/                 run_load.py, analyze.py, run_all.sh, results/
tests/                    parser, tools, graph paths (dummy LLM, fake store)
data/raw/                 the two regulations as fetched from EUR-Lex (Markdown)
docs/                     user guide, technical spec, technologies, eval journal, load test, design, review
docs/build_site.py        → docs/site/: the same docs as an HTML site (served at /guide/)
```

## 6. Limitations and next steps

* **Evaluation size:** 16 in-scope questions written by one person. Differences between
  variants are directional, not statistically significant. Next: an independently
  written set of 50+ questions, and LLM-as-judge plus human scoring of claim support.
* **Long enumerations:** Art. 5 spans 4 chunks, and lists can come back incomplete
  (eval q02). Next: neighbour-chunk expansion.
* **Throughput:** with one Ollama slot, requests queue at the model. See the load-test
  recommendations.
* **Law as code:** fine and date rules are hand-encoded and need review when the law
  changes. Next: generate the tool tables from the consolidated text, with tests.
* **No multi-turn memory or authentication.** The graph accepts a checkpointer for
  conversation state, but it is not wired in.
* **Smaller model for cheap steps:** route the guard (and the rewriter) to `qwen3.5:4b` and
  measure the effect on quality and latency.
