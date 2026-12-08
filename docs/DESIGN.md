# Design: EU AI Act agentic RAG assistant

Status: approved 2026-12-08 (architecture "plan, then execute").

## 1. Problem

Companies that build or deploy AI in the EU must work out, per system, which AI Act
obligations apply, from when, and what non-compliance costs. Since 27 July 2026 the
answer also depends on the **Digital Omnibus on AI (Reg. 2026/1744)**, which rewrote
parts of the AI Act (Reg. 2024/1689) — most visibly it moved the high-risk deadlines
(Annex III → 2 Dec 2027, Annex I → 2 Aug 2028) and added SMC fine caps.

A typical question mixes three kinds of work:

> "We sell a CV-screening tool. Is it high-risk, from when must we comply,
> and what is our maximum fine at €2bn turnover?"

* legal lookup (Art. 6, Annex III point 4),
* a date computation that must reconcile the original Act with the Omnibus,
* an arithmetic rule ("€15M or 3 %, whichever is higher; lower for SMEs/SMCs").

Single-shot RAG fails here: one retrieval cannot cover three sub-questions, a 9B model
is bad at arithmetic, and the amended text lives in a *different* document from the
article it amends. That is why the solution is agentic: decompose, route each part to
the right tool, then verify that the answer is grounded.

## 2. Architecture

```
                 ┌──────────┐ out of scope ┌────────┐
 question ──▶    │  guard   │─────────────▶│ refuse │──▶ END
                 └────┬─────┘              └────────┘
                      ▼ in scope
                 ┌──────────┐◀──────────────── replan (max 1)
                 │ planner  │                      │
                 └────┬─────┘                      │
          Send() fan-out, one per subtask          │
     ┌────────────────┼────────────────┐           │
     ▼                ▼                ▼           │
 run_subtask      run_subtask      run_subtask     │
 (search → RAG    (fine_calculator) (deadline_calculator)
  subgraph)                                        │
     └────────────────┼────────────────┘           │
                      ▼                            │
                 ┌────────────┐                    │
                 │ synthesizer│                    │
                 └────┬───────┘                    │
                      ▼                            │
                 ┌────────────┐  unsupported claims│
                 │  verifier  │────────────────────┘
                 └────┬───────┘
                      ▼ grounded (or retry budget spent → answer with caveat)
                     END
```

Main graph nodes (6): `guard`, `refuse`, `planner`, `run_subtask`, `synthesizer`,
`verifier`.

* **Autonomous decisions:** guard routing, planner choosing tools and arguments, the
  verifier's replan loop, the RAG subgraph's retry loop.
* **Decomposition:** the planner emits 1–4 typed subtasks; LangGraph `Send` runs them
  in parallel, each as an independent unit of work.
* **State:** a typed `AgentState`; subtask results and per-node trace events are merged
  with `operator.add` reducers, so the UI and the load test can read every
  intermediate result and timing.

### RAG subgraph (separate compiled `StateGraph`, called from `run_subtask`)

`retrieve → rerank → grade ─(weak & retries left)→ rewrite → retrieve`
`                         └(good)→ link_amendments → END`

* **retrieve:** hybrid search in Qdrant — dense `BAAI/bge-small-en-v1.5` + sparse BM25,
  fused with RRF (Qdrant Query API).
* **rerank:** cross-encoder `ms-marco-MiniLM-L-6-v2`, keep top 5.
* **grade:** one LLM call grades all 5 passages (relevant / not); if fewer than 2 are
  relevant and no retry has happened, **rewrite** the query and loop once.
* **link_amendments:** deterministic: for every AI Act article retrieved, attach the
  Omnibus amendment that changes it (metadata join on `amends`). This is what makes
  answers reflect the law *as amended* rather than the 2024 text.

### Tools

| Tool | Kind | Why not let the LLM do it |
|---|---|---|
| `search_ai_act` | retrieval (RAG subgraph) | — |
| `fine_calculator` | deterministic, Art. 99 / 101 + Omnibus Art. 99(6a) | "whichever is higher/lower" and SME vs SMC rules are easy for a 9B model to get wrong |
| `deadline_calculator` | deterministic, Art. 113 / 111 as amended | dates changed in 2026; the model's training data predates that |

## 3. Data and ingestion

Sources: official EUR-Lex HTML of Reg. 2024/1689 and Reg. 2026/1744 (fetched once,
stored as Markdown in `data/raw/`, so builds are offline and reproducible).

Structure-aware chunking, not fixed windows:

* AI Act **articles** → one chunk per article, long articles split on numbered
  paragraphs (≈1,500 chars max), each chunk prefixed with `Article N — Title`.
* **Annexes** → split on top-level points.
* **Recitals** → one chunk each (interpretive context, `doc_type=recital`).
* Omnibus **amendment points** → one chunk each, with `amends="Article N"` metadata.

Every chunk carries `source`, `doc_type`, `article`, `title`, `chapter`, `citation`.

## 4. Model choice

`qwen3.5:9b` (Q4, 6.6 GB) on Ollama, on an Apple M6 / 16 GB Mac mini, run outside
Docker, since Docker on macOS has no GPU access. Reasons: reliable JSON-schema
output at 9B; thinking disabled for latency. Trade-off vs 4B: about 2× slower, but
better planning and grading. Every LLM call uses JSON-schema structured output,
except the synthesizer's.

`LLM_BACKEND=dummy` swaps in a deterministic rule-based LLM so the whole stack, the
tests and CI run without a model.

## 5. Runtime

* `api` — FastAPI, `POST /chat` streams NDJSON node events (`graph.astream`), `/health`.
* `ui` — Streamlit; shows the plan, each subtask, retrieved passages with scores,
  tool outputs, verifier verdict and per-node timings.
* `qdrant` — vector DB.
* `ollama` — on the host by default (`OLLAMA_BASE_URL`); an optional compose profile
  runs Ollama in a container (CPU) for machines without a host install.

## 6. Evaluation

`eval/questions.yaml`: 16 questions — single-article lookups, multi-part questions,
Omnibus-sensitive dates, fine computations (SME/SMC), and out-of-scope traps. Each
has gold labels: expected articles, expected tools, required facts, must-refuse.

Metrics:
* **Node level:** guard accuracy; planner tool-selection precision/recall; retrieval
  article recall@5 and MRR, comparing dense, hybrid and hybrid+rerank (ablation).
* **End-to-end:** required-fact coverage (string/number match), citation validity
  (cited articles ⊆ retrieved evidence), tool-answer exactness for fines/dates,
  and verifier pass rate.

## 7. Load test

`loadtest/run_load.py`: 100 queries sampled from a template pool, issued against the
API at concurrency 1, 2 and 4. Collected: end-to-end p50/p95/p99, throughput, and
per-node / per-LLM-call timings (Ollama `prompt_eval_duration`, `eval_duration`,
queueing), so the bottleneck is measured, not guessed. Expected: LLM decode
dominates, and the queue at Ollama dominates under concurrency. Optimisations will
be measured, e.g. `OLLAMA_NUM_PARALLEL`, merging grade into rerank, caching.
