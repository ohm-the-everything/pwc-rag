# Technologies and trade-offs

This document explains each technology in the stack: what it does here, why it was
chosen, which alternatives were considered, and what the choice costs. Versions are
the ones locked in `uv.lock` and tested on 8 December 2026.

## Overview

| Layer | Technology (version) | Role |
|---|---|---|
| Agent orchestration | LangGraph 1.2.25, langchain-core 1.9.2 | main graph, RAG subgraph, `Send` fan-out, state reducers, streaming |
| LLM runtime | Ollama 0.40.21, MLX runner, on the host | serves `qwen3.5:9b` on the Apple GPU |
| LLM client | langchain-ollama 1.2.0 | async chat calls, JSON-schema constrained output, token/timing metadata |
| LLM | Qwen 3.5 9B (`qwen3.5:9b`, 9.7B params, 4-bit `nvfp4`, 7.6 GB, digest `d63f830f28d5`, Apache-2.0) | guard, planner, rewriter, synthesizer, verifier |
| Vector database | Qdrant 1.16 (server in Docker) / qdrant-client 1.20 embedded mode | dense + sparse vectors, RRF fusion, payload filters |
| Embeddings / rerank | fastembed 0.9.1 on onnxruntime 1.32 | `BAAI/bge-small-en-v1.5` (dense, 384-d), `Qdrant/bm25` (sparse), `Xenova/ms-marco-MiniLM-L-6-v2` (cross-encoder) |
| Schemas, config | Pydantic 2.14, pydantic-settings 2.16 | LLM output schemas, tool arguments, env-based settings |
| API | FastAPI 0.165, Uvicorn 0.56 | `POST /chat` NDJSON stream, `GET /health` |
| UI | Streamlit 1.68 (+ pandas) | live step log, plan, passages, tool outputs, timings |
| Packaging | uv 0.13, Python 3.12 | locked, reproducible environment, fast Docker builds |
| Containers | Docker Engine 29 via Colima 0.10 (macOS), Docker Compose 5.8 | qdrant, indexer, api, ui, optional ollama |
| Eval / load test | PyYAML, httpx, numpy, matplotlib | gold set, closed-loop load generator, report + charts |
| Quality | pytest, ruff | offline tests with a dummy LLM, fake retrieval and a temporary Qdrant store |
| Data | EUR-Lex HTML of Reg. 2024/1689 and Reg. 2026/1744 (stored as Markdown) | the only knowledge source |

---

## 1. LangGraph: orchestration

**What it gives us.**
* A typed `StateGraph` with reducers. `results` and `trace` merge results from parallel
  branches with `operator.add`.
* Conditional edges for the guard, verifier and grading decisions.
* `Send` for map-style fan-out: one `run_subtask` per planned subtask, in the same
  super-step, joined automatically before `synthesizer`.
* Subgraphs compiled separately, with their own input and output schemas
  (`RagInput`/`RagOutput`).
* `astream(..., subgraphs=True)`, which streams node updates from the parent and from
  the RAG subgraph. The API forwards them to the UI.

**Alternatives.**
* *Plain Python with asyncio.* Simpler, but we would rebuild state merging, routing,
  streaming and subgraph events, and lose a recognisable architecture.
* *LangChain AgentExecutor / `create_react_agent`.* A tool-calling loop: less code,
  but a 9B model loops or picks wrong tools, and the decomposition isn't visible as a
  step.
* *CrewAI / AutoGen multi-agent.* Each "agent" adds conversational LLM calls. Decode
  time sets our latency, so every extra call is seconds, and it is too much machinery
  for three tools. (Not benchmarked; an argument from the measured cost per call.)

**Trade-offs we accepted.**
* `Send` fan-out runs branches concurrently, but with one Ollama slot the LLM work
  inside them is serialised anyway. The parallelism pays off for retrieval and tools,
  and for LLM calls once Ollama serves more than one slot (see the load test).
* The state is in memory, with no checkpointer: there are no multi-turn conversations
  or resume. The `build_graph(checkpointer=...)` hook is there, but the prototype
  answers one question per request.

## 2. LLM: Qwen 3.5 9B on Ollama (MLX)

**Why a 9B local model.** The brief excludes paid APIs. On a 16 GB Apple M6 the
practical ceiling is about 9–14B at 4-bit, next to Docker and the app (our estimate from
model sizes, not a benchmark). Qwen 3.5 has
reliable tool and JSON behaviour at this size, and Ollama exposes JSON-schema
constrained decoding (`format=<schema>`).

**Why Ollama on the host, not in Docker.** Docker on macOS runs in a Linux VM without
Metal GPU access, so a containerised model would run on the VM's CPU. We did not
benchmark that; CPU decode of a 9B model is generally several times slower than Metal. Compose therefore points the API at `host.docker.internal:11434` (verified
under Colima). A `--profile ollama` service exists for Linux/NVIDIA hosts or machines
without a host install.

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| **qwen3.5:9b (chosen)** | good structured output, 256K context, about 35 tok/s decode here (measured) | 7.6 GB on disk + KV cache; decode-bound latency | best quality that fits |
| qwen3.5:4b | faster decode and about half the memory (expected, not measured) | weaker planning/grading expected; not measured on our set | candidate for the guard only (next step) |
| qwen3.5:27b / gemma4:27b | stronger reasoning | 17–20 GB (download sizes), doesn't fit next to Docker | no |
| thinking mode on | better reasoning on hard questions | multiplies output tokens, and output tokens are the bottleneck | off (`reasoning=False`) |
| Dummy LLM | runs anywhere, deterministic | not intelligent | kept for tests/CI/demo (`LLM_BACKEND=dummy`) |

**Settings and why.**
* Temperature 0, for reproducibility.
* `num_ctx=8192`: the largest prompts measured are 3.5K tokens (Run 9) and 4.1K (Run 4,
  grading off). A bigger context costs KV memory per parallel slot.
* Output caps: 1024 tokens for structured calls (400 truncated JSON in Run 1) and 700
  for the answer.
* `keep_alive=30m`, so the model is not reloaded between requests (a cold load took
  about 9 s in our traces).

## 3. Structured output instead of free tool calling

Every LLM decision is a Pydantic model compiled to JSON schema and enforced by Ollama's
grammar: `GuardDecision`, `Plan` (a discriminated union of `SearchStep | FineStep |
DeadlineStep`), `Grades`, `Rewrite` and `Verdict`. The tools are LangChain `@tool`s with
Pydantic argument schemas, and the *planner* fills those arguments.

* **Pro:** a small model can't produce a malformed tool call. Arguments are validated
  (`allow_inf_nan=False`, `ge=0`, enums), and the code repairs what is missing. A fine
  call without a turnover becomes a search; the turnover is parsed from the question
  as a fallback.
* **Con:** less flexible than open tool calling. Adding a tool means a new step type.
  We accept that, because predictability matters more in a compliance setting.
* **Lesson (Run 4):** schema shape drives latency. Flat objects with optional fields
  made the model write every field as `null`; the discriminated union cut planner
  output by more than half. The MLX runner does not enforce `maxLength`; it truncates
  the JSON instead. So free-text fields that nothing reads were removed, not capped.

## 4. Retrieval: Qdrant + fastembed (dense + BM25 + cross-encoder)

**Qdrant.** It supports dense and sparse named vectors in one collection, server-side
RRF fusion (`prefetch` + `FusionQuery`), payload indexes, and keyword filters on array
fields (`amends` ∋ "Article 99"), which power amendment linking and exact article
lookup. The same client API runs embedded (a local folder, no server) for development
and tests, or as a server in Docker.
* *Alternatives:* Chroma (no native sparse/hybrid in the same query), FAISS (no
  payload filters, no server), pgvector (adds Postgres and BM25 plumbing), Elasticsearch
  or OpenSearch (heavy for 800 chunks).
* *Trade-off:* embedded Qdrant takes an exclusive lock on its folder and is not
  thread-safe. We serialise calls with a lock and use one process; the Compose
  deployment uses the server. While the API is running, scripts such as the eval
  cannot use the embedded store.
* *Index versioning:* each build goes into `aiact_<fingerprint>` (texts, payloads,
  models), and the `aiact` alias is switched once the upload is verified. A changed text
  is detected and rebuilt, and readers never see a half-built index. The cost is one
  extra collection on disk during a rebuild.

**fastembed (ONNX).** The dense, sparse and reranker models run on onnxruntime, with no
PyTorch. This keeps the image smaller (a PyTorch install is typically 1–2 GB on its
own) and the CPU inference fast enough for this corpus (measured per-node times are in
LOADTEST.md).
* `bge-small-en-v1.5` (384-d, 67 MB): a strong small English embedder. *Trade-off:*
  weaker than bge-large or e5-large on paraphrase, which BM25 and the reranker
  compensate for.
* BM25 (`Qdrant/bm25`, IDF computed by Qdrant): exact legal terms such as "Annex III",
  "deployer" or "Article 50" matter a lot in this domain.
* `ms-marco-MiniLM-L-6-v2` cross-encoder: the cheap, standard reranker. *Trade-off:*
  trained on web QA, not law. The calibration in `docs/EVAL_JOURNAL.md` shows its
  scores correlate only loosely with the LLM's relevance judgement, yet as the
  grading gate they gave better end-to-end answers.

**Measured (Run 0, like-for-like at top 5):** hybrid RRF has the best MRR (0.61), and
the cross-encoder the best recall@5 (0.78 vs 0.72). On raw questions, amendment links
add no provision-level recall; their value shows in the answers (the amended rule next
to the original). On the agent's planned queries, the gold provisions reached the
synthesizer in 0.63–0.94 of cases across runs (Run 1 lowest, Run 5 highest). The variance is mostly the planner's
choice of query (EVAL_JOURNAL.md, Run 9).

## 5. Chunking: structure-aware, amendment-aware

The EUR-Lex text is parsed into articles, split at numbered paragraphs (about 1,500
characters at most; the longest chunk is 1,501); annexes one chunk per top-level point (`Annex III(4)`; with the section
where an annex restarts its numbering, e.g. `Annex VIII Sec. B(1)`); recitals; and
Omnibus amendment points with `amends=[…]` metadata (all 43 parsed and unit-tested).
Each chunk is embedded with a header naming its source, provision and title.
* *Pro:* every passage maps to a citable provision, and amendment linking is a metadata
  join rather than something the model has to infer. Chunks go to the synthesizer
  whole: an earlier 1,100-character cut once removed exactly the inserted Art. 99(6a)
  sentence. Prefill is about 28× cheaper per token than decode (about 1,000 vs 35
  tok/s), but not free: whole chunks made the verifier's call prefill-heavy (see
  LOADTEST.md). The trade-off is correctness over roughly a second per call.
* *Con:* long enumerations (Art. 5's ten practices) span several chunks, and the top 5
  may hold only some of them (eval q02). Fixed-size windows would not fix this either;
  neighbour expansion would, at a prompt-token cost.
* *Why not consolidate the law first* (apply the Omnibus to produce the amended Act
  text)? That would be the production answer, but it needs a reliable legal
  consolidation step. EUR-Lex publishes official consolidated versions some time after
  amendments. Linking keeps both texts visible and citable, which also makes the
  answer's provenance clear.

## 6. Deterministic legal tools

`fine_calculator` (Art. 99(3)–(6), new Art. 99(6a) for SMCs, Art. 101 for GPAI) and
`deadline_calculator` (Art. 113 as amended, Art. 111 transitional rules) are plain
Python with unit tests against the regulation text.
* *Pro:* exact answers for the parts LLMs get wrong. The single-shot baseline invented
  a 10% rate. The model's training data predates the 2026 dates.
* *Con:* the rules must be maintained by hand when the law changes, and they encode
  one reading of the text (e.g. the SMC relief excludes Art. 5 breaches). Each output
  carries its legal basis, so a reviewer can check it.

## 7. API and UI: FastAPI NDJSON + Streamlit

**FastAPI** streams one JSON line per finished node (`application/x-ndjson`), then a
final event with the answer, plan, results and full trace. NDJSON over plain HTTP is
easier to consume from Streamlit, curl and the load generator than SSE or WebSockets.
Synchronous ONNX and Qdrant work runs in `asyncio.to_thread`, so the event loop stays
free.

**Streamlit** fits a prototype UI that must *show the agent working*. It has live status
containers, expanders for passages, and charts for timings, all in about 200 lines.
*Trade-off:* the script reruns on every interaction, and there are no multi-user
sessions or authentication. That's fine for a demo, not for production.

## 8. Packaging and runtime: uv, Docker, Colima

* **uv:** a lockfile-exact environment (`uv sync --frozen`) locally and in Docker. A
  cached dependency layer gives fast rebuilds.
* **One image, several commands:** the indexer, API and UI share an image, so there is
  one build to keep reproducible. The ONNX models are **baked into the image** at build
  time, so nothing is downloaded at runtime. *Trade-off:* the image is 2.5 GB, mostly
  onnxruntime, Streamlit/pandas and the models. Separate slim API and UI images would
  shrink it.
* **Compose ordering:** `qdrant` (healthcheck) → `indexer` (one-shot, `--if-missing`,
  idempotent) → `api` (healthcheck on `/health`) → `ui`.
* **Colima instead of Docker Desktop:** it installs through Homebrew without an admin
  password and is free for any use. *Trade-off:* its VM reserves 4 GB of RAM on a
  16 GB machine. For the load test we ran the API natively and stopped the VM, so
  swapping would not distort the timings.

## 9. Observability

The `@traced` decorator records, for every node, its wall time, and for every LLM call
the prompt and completion tokens, prefill time, decode time, load time and the residual
(queueing + HTTP). This comes from Ollama's response metadata and is stored in
`state["trace"]`.
* *Pro:* the UI, the eval and the load test all read the same numbers. The bottleneck
  analysis rests on measured decode and prefill seconds, not guesses.
* *Con:* the residual "overhead" combines queueing at Ollama with HTTP and client time.
  Under concurrency it is mostly queueing, but it is not measured separately. LangSmith
  or OpenTelemetry tracing would be the production upgrade.
* *Parallel branches:* calls from parallel subtasks overlap in time. Each call records
  its start, and the load-test analysis takes the union of call intervals for "time
  waiting on the LLM". It reports summed call-seconds separately, as work.

## 10. Summary of key trade-offs

| Decision | We gained | We gave up |
|---|---|---|
| Plan-and-execute with typed steps | predictable small-model behaviour; each step evaluable | open-ended tool use |
| Local 9B on the host GPU | no paid API, data stays local | about 35 tok/s, so 10–40 s answers |
| Deterministic fine/date tools | exact, cited amounts and dates | manual upkeep when the law changes |
| Amendment linking (not consolidation) | the amending text is shown next to the provision, with provenance (up to 4 linked passages per search) | the reader sees two texts, not one; retrieval must find one of them |
| Reranker-gated grading (not LLM) | 13 vs 11 of 16 correct (rubric v2), −1.5 LLM calls/q | a judge not trained on legal text |
| Verifier with one revision + code checks | caught "€35m or 3%", invalid citations, missing tool figures; caveat when unverified | +1 LLM call per answer; some false alarms (q04); needs a regression test per rule (Run 8) |
| Embedded Qdrant for dev | zero-setup local runs | single process; use the server for concurrency |
| One fat image | one reproducible build | 2.5 GB image |
