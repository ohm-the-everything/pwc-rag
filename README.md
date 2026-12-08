# EU AI Act compliance assistant: an agentic RAG prototype

A LangGraph agent that answers compliance questions about the **EU AI Act
(Regulation (EU) 2024/1689)** *as amended by the* **Digital Omnibus on AI
(Regulation (EU) 2026/1744)**. It splits a question into subtasks, runs them in parallel
through a corrective-RAG subgraph and two deterministic legal calculators, writes an
answer with article-level citations, and fact-checks that answer before returning it.
Everything runs locally on an open-weight model (`qwen3.5:9b` via Ollama), with no paid APIs.

> Prototype for a take-home assignment. Not legal advice.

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
| Streamlit UI showing agent steps + RAG result | `ui/app.py` |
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
  `link_amendments` node is a metadata join, so the grader and the synthesizer always see
  the amended rule next to the 2024 text.
* **Hybrid retrieval + rerank.** Legal text mixes exact terms (article numbers, "Annex
  III", "deployer") with paraphrase. Dense `bge-small-en-v1.5` + BM25 sparse vectors
  are fused with RRF in Qdrant, and an `ms-marco-MiniLM-L-6-v2` cross-encoder reranks
  the top 20 down to 5. Queries that name a provision ("Article 50") also get an exact
  metadata lookup. All models are ONNX via fastembed: no PyTorch, small image.
* **Corrective loops with budgets.** RAG: 1 query rewrite. Main: 1 revision (replan *or*
  repair). Worst-case cost is bounded, which matters for the load test.
* **Verifier = code + LLM.** Code checks that every cited label exists in the evidence,
  that there is at least one citation, and that tool amounts and dates appear unchanged.
  The LLM checks claim support. When the budget is spent, the answer goes out with an
  explicit list of unverified claims.
* **Observability built in.** A `@traced` wrapper records each node's wall time and every
  LLM call's prompt/completion tokens, prefill, decode and residual (queue + HTTP) time.
  The UI and the load-test analysis read the same trace.

### Model choice

`qwen3.5:9b` (Q4, about 6.6 GB) on Ollama's MLX runner on the host GPU (Apple M6, 16 GB).

| Option | Why not / trade-off |
|---|---|
| qwen3.5:4b / 2b | Faster (smaller decode cost per token), but expected to plan and grade multi-part legal questions less reliably (see §6 for a measured comparison) |
| qwen3.5:27b, gemma4 27b | Better reasoning, but needs 17–20 GB, which doesn't fit next to Docker in 16 GB |
| Paid API models | Not allowed by the brief |
| LLM inside Docker | Docker on macOS has no GPU access; CPU inference of a 9B model is about 10× slower |

Thinking mode is disabled (`reasoning=False`): it multiplies decode tokens, and every
call here is a narrow structured decision. Output is capped per call type (400 tokens
for structured calls, 700 for the answer).

## 3. Repository layout

```
src/aiact/
  config.py               settings (env vars)
  llm.py                  Ollama / dummy LLM, per-call timing + token stats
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
ui/app.py                 Streamlit UI
eval/                     questions.yaml (18 gold-labelled), run_eval.py
loadtest/                 run_load.py (closed-loop), analyze.py (report + charts)
tests/                    parser, tools, graph paths (dummy LLM, fake store)
data/raw/                 the two regulations as fetched from EUR-Lex (Markdown)
docs/DESIGN.md            design notes
```
