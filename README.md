# EU AI Act compliance assistant: an agentic RAG prototype

A LangGraph agent that answers compliance questions about the **EU AI Act
(Regulation (EU) 2024/1689)** *as amended by the* **Digital Omnibus on AI
(Regulation (EU) 2026/1744)**. It splits a question into subtasks, runs them in parallel
through a corrective-RAG subgraph and two deterministic legal calculators, writes an
answer with article-level citations, and fact-checks it before returning it.
Everything runs locally on an open-weight model (`qwen3.5:9b` via Ollama), with no paid APIs.

> Prototype for a take-home assignment. Not legal advice.

## Quick start

```bash
# no model at all: the whole app with a rule-based stand-in for the LLM
LLM_BACKEND=dummy docker compose up --build         # UI http://localhost:8501, API :8000

# Docker Compose with Ollama on the host
docker compose up --build

# native (macOS, Apple Silicon): best performance
brew install uv ollama && brew services start ollama && ollama pull qwen3.5:9b
uv sync --all-extras
uv run python -m aiact.ingest.build_index
uv run uvicorn aiact.api.server:app --port 8000 &   # add ALLOW_RUNTIME_CONFIG=true to edit prompts/settings in the UI
uv run streamlit run ui/app.py

# tests (no model, no index needed)
uv sync --all-extras && uv run pytest
```

Other modes, configuration and troubleshooting: [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

## The problem

The AI Act is being applied in stages, and in July 2026 the Digital Omnibus changed it
again: later high-risk deadlines, new prohibitions, a fine carve-out for small mid-caps.
A typical question mixes three kinds of work:

> "We sell a CV-screening tool. Is it high-risk, from when must we comply, and what is
> our maximum fine at €2bn turnover?"

That takes a legal lookup (Art. 6 and Annex III point 4), a date that reconciles the 2024
text with the 2026 amendment, and an arithmetic rule ("€15M or 3 %, whichever is higher").
Plain RAG struggles with it for four reasons, and each one shaped the design:

* **One retrieval can't cover three sub-questions.** The agent plans subtasks and runs them
  in parallel.
* **Amendments sit in a different document from the text they amend.** The RAG subgraph
  joins each retrieved article to its Omnibus amendment.
* **Small models are unreliable at dates and arithmetic.** Both come from tested code.
* **Legal answers must be grounded.** A verifier checks citations, figures and claims, then
  accepts the answer, plans again or sends it back for repair.

## Architecture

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
| ≥5 nodes in the main workflow | `guard`, `refuse`, `planner`, `run_subtask`, `complete_evidence`, `synthesizer`, `verifier` (`src/aiact/graph/nodes.py`) |
| Autonomous decisions (conditional routing) | guard → planner/refuse; verifier → accept/replan/repair; RAG grade → rewrite/END; planner chooses tools and arguments |
| Decomposition, independent execution | planner emits 1–4 typed subtasks; `Send` fans them out to parallel `run_subtask` runs |
| State for intermediate results | `AgentState`: `plan`, `results` (reducer-merged, re-sorted by id), `verdict`, `round`, `trace` with per-node timings and LLM token stats |
| ≥2 tools, one non-retrieval | `search_ai_act` (RAG subgraph), `fine_calculator`, `deadline_calculator` (`src/aiact/tools/`) |
| Dedicated modular RAG subgraph | `src/aiact/graph/rag_subgraph.py`, compiled separately, called from `run_subtask` |
| Local open-source LLM, dummy allowed | `OllamaLLM` (qwen3.5:9b) / `DummyLLM` (`src/aiact/llm.py`), switched by `LLM_BACKEND` |
| Streamlit UI showing agent steps + RAG result | `ui/views/ask.py` (plus a Test bench and a Configuration page) |
| Dockerfile + docker-compose | `Dockerfile`, `docker-compose.yml` (qdrant, indexer, api, ui, optional ollama) |

The reasons behind each choice, with the measurements, are in
[docs/DECISIONS.md](docs/DECISIONS.md).

## Results

Fully correct answers to in-scope questions, current code, Qwen3.5-9B (full precision, rented
H200), mean of 5 rounds (3 on the last row). Plain RAG is one retrieval and one writer
call with the same model, retriever and reranker.

| Question set | Agent | Plain RAG |
|---|---|---|
| Development (16) | **15.8** | 8.0 |
| Held-out (48) | **42.6** | 35.6 |
| External benchmark (20) | **19.0** | 17.0 |
| Claude-written, locked (70) | **44.0** | 23.0 |

| On the held-out set | Agent | Plain RAG |
|---|---|---|
| answers stating a figure found in no source | **0%** | 19% |
| answers citing something not in the evidence | **2.5%** | 4.2% |
| answers returned with a "not verified" note | 14% | no check |
| LLM calls per question | 4.9 | **1.0** |
| median latency (see the note below) | 28 s | **1.6 s** |

* **The agent is more accurate, and slower.** On the held-out questions in scope it leads by
  0.146 per question (paired bootstrap, 95% CI [0.033, 0.263]). It wins on fines, dates,
  amendments and multi-part questions. On simple one-article lookups plain RAG is about as
  good, and far faster.
* **Weak spots.** On the locked Claude-written set, 35% of agent answers carry a "not
  verified" note and 12% have an invalid citation. On the external set it is 20%: the same four
  questions in every round.
* **A larger model helps the agent most.** Qwen3.8-Flash-Next (one round) scores 59 of 70 on
  the locked set, but needs 50–60 GB of memory, so the local 9B model stays the reference.

**How far to trust these numbers.**
* The development set was used throughout, so its scores are optimistic. Accuracy on the
  novel held-out questions was the primary metric for choosing the reranker floor, which
  stayed at 1.0. Later fixes came from held-out and external failures, so both sets are now
  partly in-sample.
* Scoring uses keyword rubrics, checked against human reads of selected runs. They can be too
  generous.
* Plain RAG varies between batches: in an earlier batch, with an older writer prompt, it
  scored 39.0 on the held-out set, which would narrow the agent's lead.
* The latencies were not measured under equal load. The agent answered 32 questions at once,
  the plain-RAG script one at a time, so the gap at equal load is smaller than shown.
* The results come from the full-precision model on a GPU server. The Mac runs a 4-bit
  version of the same model.

Every run, with the failure it exposed and the change it led to, is in
[docs/EVAL_JOURNAL.md](docs/EVAL_JOURNAL.md). Earlier systems, the ablations and the
comparison with plain RAG in detail are in [docs/RESULTS.md](docs/RESULTS.md).

### Load test

850 requests on the Mac mini (M6, 16 GB), no errors:

| Setup | p50 | p99 | Throughput |
|---|---|---|---|
| 1 user, 1 model slot | 19.3 s | 45.3 s | 2.91 questions/min |
| 4 users, 1 slot | 66.0 s | 139.6 s | 3.44 questions/min |
| 4 users, 4 slots | **47.4 s** | 138.0 s | **4.46 questions/min** |

**The model server is the bottleneck.** An LLM call is in flight for 97–99% of request time,
and about 70% of the LLM time is decoding. Under load, requests queue for the model. Four
parallel slots add 30% throughput and cut the median by 28%, but do not shorten the tail.
Method and analysis: [docs/LOADTEST.md](docs/LOADTEST.md).

## For graders: a 15-minute path

1. **This README**, then [docs/DECISIONS.md](docs/DECISIONS.md).
2. **The code:** `src/aiact/graph/main_graph.py` (the wiring), then next to it `nodes.py` (the
   steps), `planning.py` and `verification.py` (their rules), `rag_subgraph.py` (RAG subgraph)
   and `completion.py` (evidence completion). The calculators are in `src/aiact/tools/`.
3. **[docs/EVAL_JOURNAL.md](docs/EVAL_JOURNAL.md):** how the evaluation drove the design.
4. **[docs/LOADTEST.md](docs/LOADTEST.md):** the bottleneck analysis.

These checks need no GPU and no LLM. The first run of the two eval scripts downloads the
retrieval models and builds a separate index under `data/bakeoff/`.

| Check | Command |
|---|---|
| unit and graph tests | `uv run pytest` |
| the whole app without a model | `LLM_BACKEND=dummy docker compose up --build` |
| do the gold passages reach the writer? | `uv run python eval/retrieval_eval.py` |
| saved plans, with and without evidence completion | `uv run python eval/plan_replay.py` |

With the model running, `uv run python eval/run_eval.py agent` scores the development
questions; add `--questions eval/heldout.yaml` or `eval/external.yaml` for the other sets.
`eval/aggregate_runs.py` compares repeated runs, with confidence intervals. Each saved run in
`eval/results/` records its commit, question set and settings; the `*.rescored.json` next to
it holds its scores under the current rubric.

**Clean-clone check (2026-12-10, commit bd98955).** A fresh `git clone` built with
`docker compose build --no-cache --pull` in about 60 s on the M6 mini (image 2.5 GB,
retrieval models included). `LLM_BACKEND=dummy docker compose up` then built the index
in the Qdrant container. `/health` reported 798 chunks; a multi-part question ran through
search, the fine calculator and evidence completion; the UI and `/guide/` answered;
and the API container reached the host's Ollama at `host.docker.internal:11434`.

## Documentation

The same documents are a website: https://ohm-the-everything.github.io/pwc-rag/. Every
component is also on one illustrated page: https://claude.ai/artifact/Trx6AE1WqraKWE7xfhHkZ1

| Document | Contents |
|---|---|
| [USER_GUIDE](docs/USER_GUIDE.md) | install, run, UI walkthrough, API, configuration, troubleshooting |
| [TECHNICAL_SPEC](docs/TECHNICAL_SPEC.md) | components, state and node contracts, API, every setting, failure handling |
| [DECISIONS](docs/DECISIONS.md) | why it is built this way, and the model choice |
| [TECHNOLOGIES](docs/TECHNOLOGIES.md) | every technology used and the alternatives |
| [RESULTS](docs/RESULTS.md) | detailed results, earlier systems, limitations in full |
| [EVAL_JOURNAL](docs/EVAL_JOURNAL.md) | every evaluation run in order |
| [LOADTEST](docs/LOADTEST.md) | load-test method, results, bottleneck analysis |
| [DESIGN](docs/DESIGN.md), [REVIEW](docs/REVIEW.md) | the original design note; the external review and what was done about it |

`docs/build_site.py` renders them into `docs/site/`, which is committed. CI fails if it is out
of date, and a push to `main` publishes it. The API serves the same pages at `/guide/`.

## Repository layout

```
src/aiact/
  graph/            main_graph.py (wiring), nodes.py, planning.py, verification.py, RAG subgraph,
                    evidence completion, prompts, state, tracing
  tools/            fine and deadline calculators (the law as amended)
  retrieval/        store.py (hybrid search, rerank, amendment join), query.py (references, fusion)
  ingest/           EUR-Lex text → citable chunks → Qdrant index
  evidence.py       what the writer sees, and citation validation
  grounding.py      code checks on figures, quotes and fine tiers
  llm.py            model backends: Ollama, OpenAI-compatible, Claude CLI, dummy
  scoring.py        answer checks shared by the eval and the UI Test bench
  config.py, setting_domains.py, runtime_config.py    settings, their limits, runtime changes
  api/server.py     FastAPI, NDJSON streaming of node events
ui/                 Streamlit: Ask, Test bench, Configuration, Docs
eval/               question sets, runner, scoring reports, retrieval eval, results/
loadtest/           load generator, analysis, results/
scripts/            rented-GPU runs (RunPod), A/B rounds
tests/              no model or index needed
data/raw/           the two regulations as fetched from EUR-Lex
docs/               the documents above; build_site.py → site/
```

## Main limitations

* **Unverified answers:** the verifier often gives up on harder questions and says so in the
  answer.
* **Retrieval:** the reranker floor drops some needed passages, and evidence is capped at about
  7,700 characters.
* **Law as code:** the fine and date rules are hand-encoded and need review when the law changes.
* **Evaluation:** one author wrote the development and held-out questions, and no lawyer
  reviewed the answers.
* **No conversation memory or authentication.**

The full list, with next steps: [docs/RESULTS.md](docs/RESULTS.md#limitations-in-full).
