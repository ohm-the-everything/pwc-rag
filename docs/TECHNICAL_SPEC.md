# Technical specification

## 1. Scope

**System:** an agentic RAG assistant that answers English-language questions about
Regulation (EU) 2024/1689 (AI Act) as amended by Regulation (EU) 2026/1744 (Digital
Omnibus on AI).

**Input:** one question, plus an optional as-of date.

**Output:** an answer that cites provisions; the plan; each subtask's evidence or tool
output; a verification verdict; and a per-node timing trace.

**Out of scope:** multi-turn memory, authentication, languages other than English,
legal texts other than the two regulations, legal advice.

## 2. Components

```
┌────────────┐  HTTP NDJSON   ┌──────────────────────────────┐   HTTP   ┌──────────────┐
│ Streamlit  │ ─────────────▶ │ FastAPI  (aiact.api.server)  │ ───────▶ │ Ollama       │
│ ui/app.py  │ ◀───────────── │   LangGraph main graph       │          │ qwen3.5:9b   │
└────────────┘                │   └─ RAG subgraph            │          └──────────────┘
                              │   fastembed (ONNX, in-proc)  │   gRPC/HTTP ┌──────────┐
                              │   tools (pure Python)        │ ──────────▶ │ Qdrant   │
                              └──────────────────────────────┘             └──────────┘
        indexer (one-shot): data/raw/*.md → parse → embed → Qdrant collection "aiact"
```

| Component | Module | Process |
|---|---|---|
| Parser | `aiact.ingest.parse` | indexer |
| Indexer CLI | `aiact.ingest.build_index` | indexer (Compose `indexer`, or by hand) |
| Store | `aiact.retrieval.store.Store` | API, eval |
| LLM adapter | `aiact.llm` (`OllamaLLM`, `DummyLLM`) | API, eval |
| Tools | `aiact.tools.fines`, `aiact.tools.deadlines` | API |
| Graphs | `aiact.graph.main_graph`, `aiact.graph.rag_subgraph` | API, eval |
| API | `aiact.api.server` | `api` |
| UI | `ui/app.py` | `ui` |

## 3. Data pipeline

### 3.1 Sources
* `data/raw/ai_act_2024_1689.md`: EUR-Lex HTML of CELEX 32024R1689, converted to
  Markdown (634 KB).
* `data/raw/omnibus_2026_1744.md`: CELEX 32026R1744 (163 KB).

Both were fetched once on 2026-12-08 and committed, so builds don't depend on
EUR-Lex, which serves automated clients a bot challenge.

### 3.2 Normalisation (`normalise_lines`)
* Non-breaking spaces become spaces.
* Table-encoded list items (`| (a) | text |`) become `(a) text`.
* `<br>` splits lines.
* Footnote anchors `[(n)](…)` are removed; Markdown links become plain text.
* Separator rows and `* * *` are dropped.

### 3.3 Segmentation
| Document part | Detection | Chunk unit | `ref` / citation |
|---|---|---|---|
| AI Act recitals | after `Whereas:`; `(n)` lines, matched strictly in sequence | one recital | `Recital 53` → `AI Act Recital 53` |
| AI Act articles | between `HAVE ADOPTED` and `Done at Brussels`; `CHAPTER`/`SECTION`/`Article N` headings | article, split at numbered paragraphs | `Article 6` → `AI Act Article 6` |
| AI Act annexes | `ANNEX [IVX]+` after the enacting terms, until `ELI:` | one top-level point | `Annex III`, point 4 → `AI Act Annex III(4)` |
| Omnibus recitals | as above | one recital | `Omnibus Recital 40` |
| Omnibus Art. 1 amendments | `(1)`…`(43)` matched in sequence (nested `(1)` inside inserted text is ignored) | one amendment point | `Amendment 40` → `Omnibus Art. 1(40) → Article 113` |
| Omnibus Arts. 2–4 | `Article N` headings | article | `Omnibus Article 4` |

**Split rule (`_split`):** pack numbered-paragraph units up to `MAX_CHARS = 1500`. A
paragraph that is longer is split at line boundaries, and a line that is longer at
sentence boundaries.

**Amendment targets (`_amended_refs`):** the AI Act provisions named in the point's first
line. For "is inserted/added" points, the heading of the inserted provision in the body
(`Article 4a`, `Annex XIV`). These are canonicalised to `Article 4a` / `Annex VIII`.

**Corpus (as built):** 799 chunks: 289 article, 107 annex, 246 recital (AI Act); 81
amendment, 68 recital, 8 article (Omnibus).

### 3.4 Chunk payload (Qdrant)
```json
{"id": "ai_act:annex-iii-4:0", "source": "ai_act", "doc_type": "annex", "ref": "Annex III",
 "point": "4", "title": "High-risk AI systems referred to in Article 6(2)", "chapter": "",
 "text": "4. Employment, workers’ management …", "amends": [], "part": 0,
 "citation": "AI Act Annex III(4)", "source_label": "AI Act (Reg. 2024/1689)"}
```
Payload indexes (keyword): `source`, `doc_type`, `ref`, `amends`.

### 3.5 Vectors
| Name | Model | Type |
|---|---|---|
| `dense` | `BAAI/bge-small-en-v1.5` | 384-d, cosine |
| `bm25` | `Qdrant/bm25` | sparse, `Modifier.IDF` (IDF computed by Qdrant) |

The embedded text is `"<source label> — <ref>[ point N]: <title> (amends …)\n<text>"`.
Building the index takes about 33 s natively on the M6, about 48 s in the Colima VM.

## 4. Retrieval contract (`Store`)

| Method | Behaviour |
|---|---|
| `search(q, k=20, mode)` | `hybrid`: prefetch dense top-2k and BM25 top-2k → RRF → top k. `dense` / `sparse` for ablation. |
| `rerank(q, passages, k=5)` | cross-encoder on `"<citation> <title>\n<text>"`; sets `rerank_score` (logit) and returns the top k |
| `amendments_for(refs)` | all amendment chunks whose `amends` contains any of `refs` (≤ 200) |
| `by_refs(refs, limit)` | AI Act chunks whose `ref` is in `refs`, in corpus order (exact lookup) |

Thread safety: a process-wide lock around every Qdrant call. In embedded mode only one
process may open `data/qdrant`.

## 5. Agent graphs

### 5.1 State (`aiact.graph.state.AgentState`)
| Key | Type | Written by | Notes |
|---|---|---|---|
| `question` | str | input | |
| `today` | ISO date | input / guard | `TODAY` env or the request; else the system date |
| `in_scope` | bool | guard | |
| `plan` | list[Subtask] | planner | the latest round's subtasks |
| `round` | int | guard (0), verifier (+1 per revision) | revision budget `MAX_REVISIONS=1` |
| `results` | list[SubtaskResult], **reducer `add`** | run_subtask | merged from parallel branches, sorted by `id` before use |
| `answer`, `citations` | str, list[str] | synthesizer / verifier (caveat) | |
| `verdict` | dict | verifier | `grounded, unsupported_claims, missing_evidence, invalid_citations, no_citations, action` |
| `trace` | list[TraceEvent], **reducer `add`** | every node (`@traced`) | `{node, graph, ms, llm:[CallStats], detail}` |

### 5.2 Main graph nodes
| Node | LLM call (schema) | Reads | Writes | Routing |
|---|---|---|---|---|
| `guard` | `GuardDecision{in_scope}` | question | in_scope, today, round=0 | `after_guard`: planner \| refuse |
| `refuse` | – | – | answer (fixed text) | → END |
| `planner` | `Plan{subtasks: (SearchStep\|FineStep\|DeadlineStep)[1..4]}` | question, verdict (on replan), results | plan | `fan_out`: `Send("run_subtask", …)` × N |
| `run_subtask` | – (the RAG subgraph may call the LLM) | SubtaskState | results += [1], trace += RAG events | → synthesizer (join) |
| `synthesizer` | free text | results, verdict (on repair) | answer, citations | → verifier |
| `verifier` | `Verdict{grounded, unsupported_claims, missing_evidence}` | question, results, answer | verdict, round, answer (caveat on give-up) | `after_verify`: planner (replan) \| synthesizer (repair) \| END |

**Planner post-processing (`validate_plan`).**
* A fine step needs a turnover; if missing, it is parsed from the question
  (`€2bn`, `EUR 40 million`). Still missing → it becomes a search.
* A deadline step with an unknown obligation becomes a search.
* Duplicates are dropped and the list is capped at `MAX_SUBTASKS=4`. An empty plan
  becomes one search on the question.
* On a replan, subtasks already executed are dropped.

**Verifier decision.**
```
problems = invalid citations (not an evidence label nor a paragraph refinement of one)
         + "no citations" (if evidence exists)
         + tool amount not stated (tolerant: 60,000,000 / 60 million / €60m)
         + tool date not stated (2 December 2027 / 2 Dec 2027 / December 2, 2027 / ISO)
grounded = LLM.grounded and not problems
action   = accept   if grounded
         | give_up  if round >= MAX_REVISIONS   (answer + "⚠️ not verified: …")
         | replan   if LLM.missing_evidence non-empty
         | repair   otherwise
```

### 5.3 RAG subgraph (`rag_graph`, input `{query}`, output `{query, relevant, retries, grading, trace}`)
| Node | Work | LLM |
|---|---|---|
| `retrieve` | hybrid top-20, plus exact `by_refs` for any `Article N` / `Annex X` named in the query | – |
| `rerank` | cross-encoder → top 5 | – |
| `link_amendments` | AI Act provision → its Omnibus points; Omnibus point → first chunk of the provision it amends; marked `linked` | – |
| `grade` | `reranker` (default): keep non-linked passages with logit ≥ `RERANK_FLOOR=1.0`; `llm`: one `Grades` call over all passages; `off`: keep all. Amendments of kept provisions are always kept. | only in `llm` mode |
| `rewrite` | runs if fewer than `MIN_RELEVANT=2` are relevant and `retries < MAX_RAG_RETRIES=1`; `Rewrite{query}` | yes |

When retries are spent with too little evidence, the top 2 passages are returned
flagged `weak`, and the synthesizer marks them "(low relevance)".

### 5.4 Evidence for synthesis (`build_evidence`)
Per search subtask: up to 4 base passages and 3 linked ones, deduplicated by chunk id,
each truncated to 1,100 characters, labelled `[citation] (title)`. Tool results are
labelled `[fine_calculator]` and `[deadline_calculator]` with their explanation text.
The valid label set feeds the citation check.

### 5.5 Worst-case LLM budget per request
guard 1 + planner 1 + per search (grade 0–2 + rewrite 0–1) + synthesizer 1 + verifier 1,
plus one revision (replan: planner 1 + its searches + synth 1 + verifier 1; or repair:
synth 1 + verifier 1). Each malformed structured output can cost one retry.
* Default mode, typical: 4–5 calls (measured mean 4.7).
* `GRADE_MODE=llm`: measured mean 6.2.

## 6. Tools

### 6.1 `fine_calculator(violation_type, annual_turnover_eur, company_size="large")`
| violation_type | fixed cap | % of worldwide turnover (preceding FY) | basis |
|---|---|---|---|
| prohibited_practice | €35,000,000 | 7% | Art. 99(3) |
| operator_obligation | €15,000,000 | 3% | Art. 99(4) (incl. Art. 25(2),(4) added by the Omnibus) |
| incorrect_information | €7,500,000 | 1% | Art. 99(5) |
| gpai_provider | €15,000,000 | 3% | Art. 101(1) |

Rule: large → higher of the two. SME → lower (Art. 99(6)). SMC → lower, but only for
the 99(4)/(5) tiers (Art. 99(6a), Omnibus). GPAI → always higher (Art. 101 has no
SME/SMC clause). The turnover must be finite and ≥ 0. The output contains
`max_fine_eur, rule, fixed_cap_eur, turnover_cap_eur, legal_basis[], explanation`.

### 6.2 `deadline_calculator(obligation, reference_date=None)`
| obligation | applies from | changed by Omnibus (original) | basis |
|---|---|---|---|
| ai_literacy | 2025-02-02 | – | Art. 113(a) |
| prohibited_practices | 2025-02-02 | – | Art. 113(a) |
| prohibited_intimate_imagery_csam | 2026-12-02 | – (new) | Art. 113(a) as amended |
| gpai_models | 2025-08-02 | – | Art. 113(b) |
| gpai_models_legacy | 2027-08-02 | – | Art. 111(3) |
| gpai_fines | 2026-08-02 | – | Art. 113 |
| governance_and_penalties | 2025-08-02 | – | Art. 113(b) |
| notified_bodies | 2025-08-02 | – | Art. 113(b) |
| transparency | 2026-08-02 | – | Art. 113 |
| transparency_watermarking_legacy | 2026-12-02 | – (new) | Art. 111(4) (Omnibus) |
| high_risk_annex_iii | 2027-12-02 | yes (2026-08-02) | Art. 113(c)(i) as amended |
| high_risk_annex_i | 2028-08-02 | yes (2027-08-02) | Art. 113(c)(ii) as amended |
| high_risk_legacy_public_authorities | 2030-08-02 | – | Art. 111(2) |
| large_scale_it_systems | 2030-12-31 | – | Art. 111(1) |
| general_application | 2026-08-02 | – | Art. 113 |

`reference_date` only drives the `days_remaining` / `status` countdown; the dates always
reflect the law as amended. Legacy-system caveats come in a `note` field.

## 7. API contract

### `GET /health`
`200 {"status":"ok","llm":"ollama:qwen3.5:9b","store":"ok (799 chunks)","grade_mode":"reranker"}`

### `POST /chat`
Request: `{"question": str (3–2000 chars), "today": "YYYY-MM-DD" | null}`.

Response `200`, `application/x-ndjson`, one event per line (values illustrative):
```json
{"type":"step","t":0.41,"node":"retrieve","graph":"rag","ms":180.2,"llm":[],"detail":{"query":"…","hits":20,"explicit_refs":["Article 6"]}}
{"type":"step","t":2.95,"node":"planner","graph":"main","ms":2510.0,"llm":[{"kind":"structured","schema":"Plan","latency_s":2.5,"prompt_tokens":824,"completion_tokens":71,"prompt_eval_s":0.7,"eval_s":1.8,"load_s":0.0,"overhead_s":0.0}],"detail":{"replan":false,"subtasks":[…]}}
{"type":"final","answer":"…","citations":["AI Act Annex III(4)","deadline_calculator"],"verdict":{…},"in_scope":true,"plan":[…],"results":[…],"trace":[…],"round":0,"latency_s":14.2}
```
On an exception: `{"type":"error","error":"…","latency_s":…}`. The HTTP status stays 200,
because streaming has already started.

## 8. Configuration (environment variables, `aiact.config.Settings`)

| Variable | Default | Meaning |
|---|---|---|
| `LLM_BACKEND` | `ollama` | `ollama` \| `dummy` |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Compose: `http://host.docker.internal:11434` |
| `OLLAMA_MODEL` | `qwen3.5:9b` | any Ollama model with JSON-schema output |
| `LLM_TEMPERATURE` | `0.0` | |
| `LLM_NUM_CTX` | `8192` | context window per request |
| `MAX_TOKENS_STRUCTURED` / `MAX_TOKENS_TEXT` | `1024` / `700` | output caps |
| `LLM_TIMEOUT_S` | `300` | per-call HTTP timeout |
| `QDRANT_URL` | unset | set to use a server (Compose: `http://qdrant:6333`); unset = embedded |
| `QDRANT_PATH` | `data/qdrant` | embedded store folder |
| `COLLECTION` | `aiact` | |
| `FASTEMBED_CACHE` | `data/models` | ONNX model cache (Docker: `/models`, baked in) |
| `RETRIEVE_K` / `RERANK_K` | `20` / `5` | candidates / kept after rerank |
| `GRADE_MODE` | `reranker` | `reranker` \| `llm` \| `off` |
| `RERANK_FLOOR` | `1.0` | min cross-encoder logit in `reranker` mode |
| `MIN_RELEVANT` | `2` | fewer relevant → rewrite |
| `MAX_RAG_RETRIES` | `1` | query rewrites per search |
| `MAX_REVISIONS` | `1` | verifier-driven replan/repair loops |
| `MAX_SUBTASKS` | `4` | |
| `USE_RERANKER` | `true` | ablation switch |
| `TODAY` | unset | freeze the as-of date |

## 9. Failure handling

| Failure | Behaviour |
|---|---|
| Malformed structured output | one retry, then a per-node fallback (guard: in scope; planner: one search; grader: keep all; rewriter: original query + "AI Act"; verifier: code checks only), recorded in the trace as `Schema:invalid#n` |
| Tool exception or invalid arguments | caught in `run_subtask`; the subtask result carries `error`; the synthesizer sees "(subtask … failed)" |
| No relevant evidence after a rewrite | top 2 passages returned flagged `weak` |
| Unverifiable answer after the revision budget | returned with an explicit "⚠️ not verified: …" note |
| Ollama unreachable at API start | the API still starts (warm-up error logged); requests fail with an `error` event |
| Graph exception | `{"type":"error"}` NDJSON event |

## 10. Performance characteristics (measured; see `docs/LOADTEST.md`)
* **Single request, warm:** p50 about 14 s, max about 41 s (sequential eval, final config).
* **Time split:** LLM decode is the large majority of server time. Prefill runs at
  about 1,000 tok/s, while decode runs at about 35 tok/s. Retrieval + rerank take about
  0.3–0.5 s per search. Tools take under 10 ms.
* **Throughput:** bounded by Ollama slots. With 1 slot, concurrent requests queue.

## 11. Testing
* `tests/test_parse.py`: corpus completeness (113 articles, 13 annexes, 43 amendment
  points in sequence), amendment targets, Annex III(4) chunk, size bounds, footnote
  stripping.
* `tests/test_tools.py`: 8 fine cases covering every tier and size rule, invalid
  input, Omnibus dates, countdown.
* `tests/test_graph.py`: the full path (all main and RAG nodes visited, amendment
  joined, verifier accepts), refusal path, plan repair, turnover parsing, tolerant
  amount/date matching, reranker grading + rewrite loop, citation parsing.

All tests run with `LLM_BACKEND=dummy` and a fake store: no model, index or network
(`uv run pytest`, under 1 s).

## 12. Security and privacy notes
* No credentials are used. The API has no authentication: bind it to localhost or a
  private network.
* Questions and answers stay on the machine. Ollama listens on `127.0.0.1` by default,
  and containers reach it via `host.docker.internal`.
* Prompt-injection surface: the only retrieved content is the two official regulation
  texts, which are fixed at build time. User input reaches the LLM only as the
  question.
