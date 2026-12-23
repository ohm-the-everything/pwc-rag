# EU AI Act compliance assistant: an agentic RAG prototype

A LangGraph agent that answers compliance questions about the **EU AI Act
(Regulation (EU) 2024/1689)** *as amended by the* **Digital Omnibus on AI
(Regulation (EU) 2026/1744)**. It splits a question into subtasks, runs them in parallel
through a corrective-RAG subgraph and two deterministic legal calculators, writes an
answer with article-level citations, and fact-checks that answer before returning it.
Everything runs locally on an open-weight model (`qwen3.5:9b` via Ollama), with no paid APIs.

> Prototype for a take-home assignment. Not legal advice.

**Documentation.** The same documents are available as a website, with a one-page
mental model to start from: https://ohm-the-everything.github.io/pwc-rag/ (see
[Documentation website](#documentation-website) below).
Every component of the chain, with what it does and why, is also on one illustrated
page: https://claude.ai/artifact/Trx6AE1WqraKWE7xfhHkZ1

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

## Documentation website

The documents above are also published as a website on GitHub Pages:
**https://ohm-the-everything.github.io/pwc-rag/**. It starts with a one-page mental
model of the system, then has a page for each document.

- **Source.** `docs/build_site.py` renders the Markdown documents into static HTML in
  `docs/site/`, and that output is committed to the repository.
- **Publishing.** The workflow `.github/workflows/pages.yml` uploads `docs/site/` to
  GitHub Pages on every push to `main` that changes it. It can also be started by hand
  from the Actions tab.
- **Updating.** After editing a document, run `uv run python docs/build_site.py`, commit
  `docs/site/` together with the Markdown change, and push to `main`.
- **Offline.** The same pages are served by the API at http://localhost:8000/guide/, or
  can be opened from `docs/site/index.html` without any server.

---

## For graders: a 15-minute path

Read in this order:

1. **This README, sections 1–3:** the problem, the graph, and the results in brief.
2. **[docs/EVAL_JOURNAL.md](docs/EVAL_JOURNAL.md):** every evaluation run with a time
   stamp, what it showed and what changed because of it. The last two sections cover the
   passage-level retrieval eval and the deterministic evidence-completion step.
3. **[docs/LOADTEST.md](docs/LOADTEST.md):** the load-test method, the bottleneck
   analysis, and the sweep over the number of parallel model slots.
4. **The code:** `src/aiact/graph/main_graph.py` (the main graph),
   `src/aiact/graph/rag_subgraph.py` (the RAG subgraph), `src/aiact/graph/completion.py`
   (deterministic evidence completion) and `src/aiact/tools/` (fines and deadlines).

These checks need no GPU and no LLM. The two eval scripts do not use the served index
(`data/qdrant`, built by `uv run python -m aiact.ingest.build_index` in about 35 s on the
M6 mini): `eval/retrieval_eval.py` builds its own index under `data/bakeoff/` for every
embedding it tests, and `eval/plan_replay.py` uses the baseline one there, building it
if it is missing. The first run downloads the retrieval models.

| check | command | what it shows |
|---|---|---|
| unit and graph tests | `uv sync --all-extras && uv run pytest` | parser, tools, every graph route (dummy LLM, fake store), API, UI views |
| the whole app without a model | `LLM_BACKEND=dummy docker compose up --build` | UI at http://localhost:8501 with the agent's steps; the dummy LLM answers from rules |
| retrieval, per passage | `uv run python eval/retrieval_eval.py` | whether the gold passages reach the writer, for the dev, held-out and external sets |
| evidence per plan | `uv run python eval/plan_replay.py` | the saved planner outputs replayed through the real subtask code, with and without evidence completion |

**Clean-clone check (2026-12-10, commit bd98955).** A fresh `git clone` built with
`docker compose build --no-cache --pull` in about 60 s on the M6 mini (image 2.5 GB,
retrieval models included). `LLM_BACKEND=dummy docker compose up` then built the index
in the Qdrant container. `/health` reported 798 chunks; a multi-part question ran through
search, the fine calculator and evidence completion; the UI and `/guide/` answered;
and the API container reached the host's Ollama at `host.docker.internal:11434`.

The answer-quality evaluation needs the model (Ollama with `qwen3.5:9b`):
`uv run python eval/run_eval.py agent` scores the 18 development questions; add
`--questions eval/heldout.yaml` (52) or `--questions eval/external.yaml` (20) for the
other two sets. `eval/compare.py` prints runs side by side (aggregate metrics only);
`eval/aggregate_runs.py` gives the mean and spread of repeated runs and the
per-question paired differences with bootstrap confidence intervals.

**What to keep in mind when reading the numbers.**
* The 18 development questions were used throughout development, so scores on them are
  optimistic. Step 7 used accuracy on the 38 novel held-out questions as the primary
  metric for choosing the reranker floor. The original floor of 1.0 stayed in place.
  Failures on the external set informed the two step 8 fixes. The later amendment,
  deadline and fine fixes came from held-out failures. Future held-out results are
  **partly in-sample**. The tables below use saved answers generated before those fixes.
* One run of 16 questions moves by ±1 from run to run. Repeated runs (5–10 per
  configuration, on a rented GPU) are in the journal, with mean, spread and range.
* Each number in this README has its result file in `eval/results/` or
  `loadtest/results/`. Each run records its commit, the hash of its question set and its
  settings.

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

With the same model, retriever and reranker, plain RAG got 33.6 of 48 held-out questions
fully correct, against 40.2 for the step 8 agent. About one plain-RAG answer in six stated a
figure not in any source (none for the agent). On simple one-article lookups, plain RAG
is about as accurate and 7–9 times faster.
See [Agent or plain RAG](#agent-or-plain-rag-measured) below.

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
                     ┌──────────────────┐  named provisions, tool legal bases,    │
                     │ complete_evidence│  whole lists (no LLM)                   │
                     └────────┬─────────┘                                         │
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
| ≥5 nodes in the main workflow | `guard`, `refuse`, `planner`, `run_subtask`, `complete_evidence`, `synthesizer`, `verifier` (`src/aiact/graph/main_graph.py`) |
| Autonomous decisions (conditional routing) | guard → planner/refuse; verifier → accept/replan/repair; RAG grade → rewrite/END; planner chooses tools and arguments |
| Decomposition, independent execution | planner emits 1–4 typed subtasks; `Send` fans them out to parallel `run_subtask` runs |
| State for intermediate results | `AgentState`: `plan`, `results` (reducer-merged, re-sorted by id), `verdict`, `round`, `trace` with per-node timings and LLM token stats |
| ≥2 tools, one non-retrieval | `search_ai_act` (RAG subgraph), `fine_calculator`, `deadline_calculator` (`src/aiact/tools/`) |
| Dedicated modular RAG subgraph | `src/aiact/graph/rag_subgraph.py`, compiled separately, called from `run_subtask` |
| Local open-source LLM, dummy allowed | `OllamaLLM` (qwen3.5:9b) / `DummyLLM` (`src/aiact/llm.py`), switched by `LLM_BACKEND` |
| Streamlit UI showing agent steps + RAG result | `ui/views/ask.py` (plus a Test bench and a Configuration page) |
| Dockerfile + docker-compose | `Dockerfile`, `docker-compose.yml` (qdrant, indexer, api, ui, optional ollama) |

### Design decisions

* **Structure-aware ingestion, versioned index.** The two regulations are parsed from
  the EUR-Lex text into 798 chunks that follow the legal structure: an article split at
  its numbered paragraphs, one annex point, one recital, or one Omnibus amendment point
  tagged with the provisions it amends. Every chunk carries a citable label
  (`AI Act Annex III(4)`). Each build writes to a new Qdrant collection named after a
  SHA-256 fingerprint of the models and chunk texts, so an unchanged corpus is not
  re-embedded. An alias then switches to it in one call, so readers never see a
  half-built index. Adding a source means adding a parser to `load_corpus`
  (`src/aiact/ingest/parse.py`); the rest of the pipeline (payload, vectors, versioned
  build) is shared. A full rebuild takes 35–45 s here; a larger corpus would need
  incremental upserts. Details: [technical spec §3](docs/TECHNICAL_SPEC.md).
* **Plan-and-execute, not a free tool-calling loop.** A 9B model handles one structured
  decision at a time well, but often picks the wrong tool or loops in an open-ended ReAct
  loop. Every LLM decision here is a JSON-schema-constrained call (Ollama `format=`), and
  the plan is validated in code: a tool call with missing arguments becomes a search,
  duplicate subtasks are dropped, and turnover is parsed from the question as a fallback.
  Each step is a separate node, so it can be timed and evaluated on its own.
* **Deterministic legal tools.** "Whichever is higher/lower", the Omnibus SMC rule
  (Art. 99(6a) covers paragraphs 4 and 5 only), and the post-2026 dates are encoded and
  unit-tested in `tools/`. Before calculation, plan validation checks whether the
  question describes an incorrect, incomplete or misleading reply to a regulator's
  request. The verifier checks the answer against the saved calculation. A paragraph
  number in the draft cannot change the fine tier.
* **Amendment-aware retrieval.** Chunks follow the legal structure: one per article or
  paragraph group, one per annex point (so `Annex III(4)` is citable), one per recital,
  and one per Omnibus amendment point, tagged with `amends=["Article 99"]`. The
  `link_amendments` node is a metadata join: when retrieval finds a provision, the
  chunks of the Omnibus points that amend it are attached (and vice versa). The
  selector budgets the retrieved changes first. If the context or four-link limit
  excludes a change, it withholds the affected base text.
  Retrieval also still has to find one of the two (see the remaining failures).
* **Evidence completion by code, before the writer.** A search can return part of a
  list or miss the provision the question names. The `complete_evidence` node fixes
  both without an LLM. It fetches provisions named in the question and the legal basis
  each tool cites, if the writer would not otherwise see them. For list questions
  ("which practices are prohibited") it adds the rest of the list in document order,
  for example every point of Art. 5(1) or of one annex section. It attaches their
  Omnibus amendments too. On replayed plans the writer then sees more of the needed
  passages: on the dev questions 0.745 → 0.883 (7 better, 0 worse), on held-out 0.552 →
  0.682 (10 better, 0 worse), for about 0.3 (dev) and 0.6 (held-out) extra passages per
  plan.
  `COMPLETE_EVIDENCE=false` turns it off.
* **Relevance gate = cross-encoder, not LLM.** The RAG `grade` node keeps passages
  above a reranker threshold and only calls the LLM to *rewrite* the query when
  retrieval is weak. The evaluation showed that LLM grading cost 1.5 extra calls per
  question and gave *worse* answers (12 vs 13 of 16 fully correct). See the eval journal.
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
* <a id="agent-or-plain-rag-measured"></a>**Agent or plain RAG: measured.** The brief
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

  Journal: "Agent versus plain RAG (step 8)".
* **Observability built in.** A `@traced` wrapper records each node's wall time and every
  LLM call's prompt/completion tokens, prefill, decode and residual (queue + HTTP) time.
  The UI and the load-test analysis read the same trace.

### Model choice

`qwen3.5:9b` (9.7B parameters, 4-bit `nvfp4`, 7.6 GB, Apache-2.0) on Ollama's MLX runner on the host GPU (Apple M6, 16 GB).

| Option | Why not / trade-off |
|---|---|
| qwen3.5:4b / 2b | Faster (smaller decode cost per token), but expected to plan and grade multi-part legal questions less reliably; not measured |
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

To evaluate the other two sets, pass `--questions eval/heldout.yaml` (52 questions)
or `--questions eval/external.yaml` (20 published benchmark questions) to the agent
or baseline. Result filenames include `-heldout` or `-external`. Rescoring uses
the recorded question file unless overridden with `--questions`. For runs with
saved passages, it replays the recorded evidence limits, answer mode and amendment
selection policy for citation and figure checks. Use the development
set for further prompt and retrieval tuning. After a rubric fix, rescore all runs on that set.
[Held-out review sheet](docs/HELDOUT_REVIEW.md) · [External review sheet](docs/EXTERNAL_REVIEW.md)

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
own development set only. The [A/B plan](docs/AB_PLAN.md) used the novel held-out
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
  The repeated-run comparison is in the [eval journal](docs/EVAL_JOURNAL.md).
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
[docs/EVAL_JOURNAL.md](docs/EVAL_JOURNAL.md); the review and dispositions are in
[docs/REVIEW.md](docs/REVIEW.md).

**Retrieval ablation (node level, raw questions, top 5):** dense recall 0.72 / MRR 0.52;
BM25 0.75 / 0.53; hybrid RRF 0.72 / **0.61**; hybrid + cross-encoder **0.78** / 0.58.

### End-to-end A/B: before and after the review work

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

### Load test and bottleneck

See [docs/LOADTEST.md](docs/LOADTEST.md) for the full method, tables and charts.

Two rounds, 850 requests, 0 errors. Closed loop, the same seeded workload, Mac mini M6.
First round (2026-12-08), one model slot unless noted:

| run | p50 | p99 | throughput |
|---|---|---|---|
| 1 user | 15.2 s | 45.3 s | 3.09 q/min |
| 4 users | 66.2 s | 153.8 s | 3.28 q/min |
| 4 users, LLM grading | 76.3 s | 197.2 s | 2.83 q/min |
| 4 users, 2 Ollama slots | 52.5 s | 169.8 s | 3.97 q/min |

Second round (2026-12-10, current code), number of parallel slots in Ollama:

| run | 1 slot | 2 slots | 3 slots | 4 slots |
|---|---|---|---|---|
| 1 user, p50 | 19.3 s | 16.4 s | – | – |
| 4 users, p50 | 66.0 s | 55.3 s | 52.9 s | **47.4 s** |
| 4 users, p99 | 139.6 s | 133.4 s | 138.8 s | 138.0 s |
| 4 users, throughput | 3.44 q/min | 3.96 | 4.10 | **4.46** |

* **Bottleneck: the model server.** 97–99% of request time has an LLM call in flight;
  the median time outside LLM calls is under 1 s. Decode is about 70% of the LLM
  time, and the synthesizer's ~340 output tokens are the largest item.
* **Under load it is queueing:** one Ollama slot is saturated by one user, so 4 users add
  only 6–18% throughput (first and second round), and the time each request's LLM calls spend outside the model
  (queue + HTTP) rises from 0 to about 50 call-seconds.
* **Optimisations measured:** cross-encoder grading instead of LLM grading keeps 2 LLM
  calls per request out of the queue (+16% throughput vs LLM grading, and better
  answers). Parallel slots turn queueing into shared decoding: with 4 slots the machine
  decodes 38% more tokens per second in total, throughput rises 30% and p50 falls 28%,
  and the first visible step comes after 1.1 s instead of 9.2 s. The tail stays where it
  was. For one user, the 2-slot run was 1.6 s faster per request, but its LLM calls
  never overlapped; most of the difference comes from the verifier asking for fewer
  revisions in that run, so it is run-to-run variation, not a slot effect.
  Recommended for several users: `OLLAMA_NUM_PARALLEL=4` (best of those measured at
  4 users). Memory and swap at 4 slots were not measured.

## 4. Quick start

```bash
# native (macOS, Apple Silicon): best performance
brew install uv ollama && brew services start ollama && ollama pull qwen3.5:9b
uv sync --all-extras
uv run python -m aiact.ingest.build_index
uv run uvicorn aiact.api.server:app --port 8000 &   # add ALLOW_RUNTIME_CONFIG=true to edit prompts/settings in the UI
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
  graph/completion.py     deterministic evidence completion (named provisions, lists)
  graph/prompts.py, tracing.py, dummy_rules.py
  api/server.py           FastAPI, NDJSON streaming of node events
  evidence.py             evidence rendering and citation validation
  scoring.py              answer checks shared by the eval and the UI Test bench
  runtime_config.py       prompts + settings at runtime (GET/PUT /config)
ui/app.py, views/         Streamlit UI: Ask, Test bench, Configuration, Docs
ui/scenarios.yaml         exploratory test scenarios with expected answers
eval/                     questions.yaml (dev), heldout.yaml, external.yaml, run_eval.py, compare.py,
                          aggregate_runs.py, retrieval_eval.py + gold_passages.yaml, plan_replay.py, results/
loadtest/                 run_load.py, analyze.py, run_all.sh, sweep.sh, results/
tests/                    parser, tools, graph paths (dummy LLM, fake store)
data/raw/                 the two regulations as fetched from EUR-Lex (Markdown)
docs/                     user guide, technical spec, technologies, eval journal, load test, design, review
docs/build_site.py        → docs/site/: the same docs as an HTML site (served at /guide/)
```

## 6. Limitations and next steps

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
