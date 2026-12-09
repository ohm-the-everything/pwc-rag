# Design: EU AI Act agentic RAG assistant

Status: approved 2026-12-08 09:45 (architecture "plan, then execute"). This is the
**original design note**, written before implementation. Where the implementation
diverged, §8 says so. The current behaviour is specified in
[TECHNICAL_SPEC.md](TECHNICAL_SPEC.md).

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

`qwen3.5:9b` (4-bit, 7.6 GB) on Ollama, on an Apple M6 / 16 GB Mac mini, run outside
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

## 8. Design review (Codex, 2026-12-08 ~09:55) and dispositions

After the first modules were written, the design and code were reviewed by OpenAI
Codex (codex-cli 0.174, read-only sandbox). Its findings, and what we did:

| # | Finding (summary) | Disposition |
|---|---|---|
| M1 | The flagship question lacks facts (company size, violation tier); don't guess | **Partly adopted.** The planner fills tool arguments only from stated facts; a fine without a turnover becomes a search (eval q16). Tool outputs name the assumed size ("for a large undertaking"). We do not ask clarifying questions: one-shot API. |
| M2 | Calculator errors: GPAI explanation cited Art. 99(7); missing Art. 25(2)/(4); non-finite input; application dates vs legacy deadlines; `reference_date` semantics | **Adopted.** Art. 101 wording, `allow_inf_nan=False`, the 25(2)/(4) tier note, a `note` field for legacy rules (Art. 111(1)–(4)), `reference_date` documented as countdown-only. |
| M3 | Fan-out/retry semantics: narrow typed worker input, stable ids, don't let completion order leak, retry only what failed, RAG subgraph with its own I/O schema | **Adopted.** `SubtaskState` payload for `Send`; ids are stable and results re-sorted before synthesis; replan drops already-executed subtasks; `RagInput`/`RagOutput` schemas; namespaced subgraph streaming to the UI. |
| M4 | The verifier must check claims, not only citation presence; distinguish missing evidence from wording | **Adopted.** Code checks (valid labels, tool amounts/dates stated) plus an LLM claim check. `replan` (missing evidence) vs `repair` (unsupported wording); on budget exhaustion the unverified claims are listed explicitly. |
| M5 | Resolve amendments *before* grading; exact lookup for named articles; dedupe; the 50-hit scroll limit | **Adopted.** `link_amendments` runs before `grade` (later bidirectional); `by_refs` exact lookup; one chunk per amendment point; limit 200. |
| M6 | Prove a clean Docker run, including the container → host Ollama URL | **Adopted.** `host.docker.internal` verified under Colima; Compose with health-checked ordering; dummy mode tested end to end. |
| S1 | Provision-level chunks (Annex III point 4 merged with point 3); include titles in reranker input | **Adopted.** Annex chunks per top-level point (`Annex III(4)`); reranker input = citation + title + text; parser unit tests. |
| S2 | Concurrency: embedded Qdrant lock, build into a fresh collection, wait for upload | **Mostly adopted.** Server Qdrant in Compose; embedded mode documented as single-process; `wait=True`. Building into a fresh collection and then swapping is not done (the indexer is a one-shot step before the API starts). |
| S3 | Eval: freeze the as-of date, provision-level gold, per-question failures, single-shot baseline, identical budgets in ablations | **Adopted.** All of it (see EVAL_JOURNAL.md). |
| S4 | Load test: concurrency 1/2/4, cold vs warm, first-progress latency, error rates, by route and retry count | **Mostly adopted.** c=1 and c=4, warm (the API warms up at start), first-step latency, per-category and per-subtask breakdowns, retry/revision rates. c=2 dropped for time. |
| S5 | Cut 9B calls before tuning parallelism; cap output tokens; measure 4B rather than claim | **Adopted.** Token diet and reranker grading (−37% output tokens, 6.2 → 4.7 calls); the 4B claim is labelled unmeasured. |
| N1/N2 | Compose after the Dockerfile works; open-loop arrival-rate test | Compose done; open-loop test not done (closed-loop only, stated as such). |

### Where the implementation diverged from §2–§7 above
* The main graph's routing after the verifier has **two** corrective paths (replan,
  repair), not one.
* The RAG subgraph order is `retrieve → rerank → link_amendments → grade`, and grading
  defaults to the cross-encoder threshold (`GRADE_MODE=reranker`), not an LLM call.
* The eval set has 18 questions (16 in scope + 2 out of scope), not 16, scored with
  rubric v2 (contradiction checks) after the final review.
* After the final review ([REVIEW.md](REVIEW.md)):
  * The verifier gained deterministic checks (fine-cap pairs, paragraph-level
    citations, whole-token amount/date matching).
  * Evidence chunks are passed whole, and all chunks of a linked amendment point are
    retrieved (the synthesizer gets up to 4 linked passages per search).
  * Annex chunks carry their section.
  * The index is versioned by a fingerprint behind an alias.
* After the human read of Run 11 (grounding, 8 Dec):
  * Every amount, percentage and date in an answer must be found in the evidence, a
    tool result or the question (code, `aiact.grounding`); one that still is not after
    the repair round is removed with a note rather than shown with a warning.
  * A fine cap tied to a provision of another penalty tier is flagged by code.
  * Fine questions without the breach, size or turnover get the exact tier overview
    from the fine tool, and the writer is told to list tiers and ask for the facts.
* Quote-backed claims (8 Dec, after Run 13 still showed a figure-free legal error):
  the writer returns claims, each with its source and a verbatim quote that code finds
  in that source; failures get one repair, then removal. Measured cost: +76% output
  tokens, +4.7 s median latency (Run 15), above the 30-40% estimated beforehand. Run 15 enabled
  this by default. After repeated runs, free text became the default. Set
  `QUOTE_CLAIMS=true` to enable quote-backed answers.
