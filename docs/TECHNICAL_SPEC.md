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
| Runtime configuration | `aiact.runtime_config` (prompts and settings, `/config`) | API |
| Scoring | `aiact.scoring` (shared by the eval and the UI Test bench) | eval, UI |
| UI | `ui/app.py` (navigation), `ui/views/` (Ask, Test bench, Configuration, Docs), `ui/common.py` | `ui` |
| Docs site | `docs/build_site.py` → `docs/site/`, served at `/guide/` | API (static files) |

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
| AI Act annexes | `ANNEX [IVX]+` after the enacting terms, until `ELI:` | one top-level point; the section is part of the identity where numbering restarts per section | `Annex III`, point 4 → `AI Act Annex III(4)`; `Annex VIII` Section B point 1 → `AI Act Annex VIII Sec. B(1)` |
| Omnibus recitals | as above | one recital | `Omnibus Recital 40` |
| Omnibus Art. 1 amendments | `(1)`…`(43)` matched in sequence (nested `(1)` inside inserted text is ignored) | one amendment point | `Amendment 40` → `Omnibus Art. 1(40) → Article 113` |
| Omnibus Arts. 2–4 | `Article N` headings | article | `Omnibus Article 4` |

**Split rule (`_split`):** pack numbered-paragraph units up to `MAX_CHARS = 1500`. A
paragraph that is longer is split at line boundaries, and a line that is longer at
sentence boundaries.

**Amendment targets (`_amended_refs`):** the AI Act provisions named in the point's first
line. For "is inserted/added" points, the heading of the inserted provision in the body
(`Article 4a`, `Annex XIV`). These are canonicalised (`article 4A` → `Article 4a`,
`annex xiv` → `Annex XIV`).

**Corpus (as built):** 798 chunks: 289 article, 106 annex, 246 recital (AI Act); 81
amendment, 68 recital, 8 article (Omnibus). Chunk ids are unique (tested).

### 3.4 Chunk payload (Qdrant)
```json
{"id": "ai_act:annex-iii-4:0", "source": "ai_act", "doc_type": "annex", "ref": "Annex III",
 "point": "4", "section": "", "title": "High-risk AI systems referred to in Article 6(2)", "chapter": "",
 "text": "4. Employment, workers’ management …", "amends": [], "part": 0,
 "citation": "AI Act Annex III(4)", "source_label": "AI Act (Reg. 2024/1689)"}
```
Payload indexes (keyword): `source`, `doc_type`, `ref`, `amends`.

### 3.5 Vectors
| Name | Model | Type |
|---|---|---|
| `dense` | `BAAI/bge-small-en-v1.5` | 384-d, cosine |
| `bm25` | `Qdrant/bm25` | sparse, `Modifier.IDF` (IDF computed by Qdrant) |

The embedded text is `"<source label> — <ref>[ section S][ point N]: <title> (amends …)\n<text>"`.
Building the index took 35–45 s natively on the M6 (measured), and 48.5 s in the
Colima VM (measured once, during the Compose run).

### 3.6 Index versions
The indexer writes to a physical collection `aiact_<fingerprint>`. The fingerprint is
a SHA-256 over the embedding model names and every chunk's payload and embedded text.
Once the upload is complete and the count is verified, the alias `aiact` is switched to
it in one `update_collection_aliases` call, and older `aiact_*` collections are
deleted. `--if-missing` skips the build only if the alias already points to the
current fingerprint. A changed text or parser therefore triggers a rebuild, and readers
never see a half-built index.

## 4. Retrieval contract (`Store`)

| Method | Behaviour |
|---|---|
| `search(q, k=20, mode)` | `hybrid`: prefetch dense top-2k and BM25 top-2k → RRF → top k. `dense` / `sparse` for ablation. |
| `rerank(q, passages, k=5)` | cross-encoder on `"<citation> <title>\n<text>"`; sets `rerank_score` (logit) and returns the top k |
| `amendments_for(refs)` | all amendment chunks whose `amends` contains any of `refs` (≤ 200) |
| `by_refs(refs, limit)` | AI Act chunks whose `ref` is in `refs`, in corpus order (exact lookup) |
| `count()` | points in the live collection (used by `/health`) |
| `build(chunks)` / `fingerprint(chunks)` / `live_collection()` | versioned build and alias switch (§3.6) |

Thread safety: a process-wide lock around every Qdrant call. In embedded mode only one
process may open `data/qdrant`.

## 5. Agent graphs

### 5.1 State (`aiact.graph.state.AgentState`)
| Key | Type | Written by | Notes |
|---|---|---|---|
| `question` | str | input | |
| `today` | ISO date | input / guard | `TODAY` env or the request; else the system date |
| `in_scope` | bool | guard | |
| `plan` | list[Subtask] | planner | the latest round's subtasks (all executed subtasks are in `results`) |
| `round` | int | guard (0), verifier (+1 per revision) | revision budget `MAX_REVISIONS=1` |
| `results` | list[SubtaskResult], **reducer `add`** | run_subtask | merged from parallel branches, sorted by `id` before use |
| `answer`, `citations` | str, list[str] | synthesizer / verifier (caveat) | |
| `verdict` | dict | verifier | `grounded, unsupported_claims, missing_evidence, invalid_citations, code_problems, llm_checked, action` |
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
* **Fine steps:** a computed fine needs a breach type and a turnover. A figure in the
  question (`€2bn`, `EUR 40 million`) wins over the model's reading. A turnover the
  question does not state is discarded (`turnover_stated`), so the tool never computes
  with an invented figure. A turnover of 0 is valid.
* **Fine tier overview:** a fine step without a breach type or turnover becomes the
  tier overview (`fine_tiers()`: all four caps with their legal basis and scope, plus
  the SME/SMC rules) and a search. A question asking for a fine amount
  (`_FINE_AMOUNT_Q`, e.g. "what is our maximum fine") always gets a fine step, so the
  writer sees every tier and does not pick one.
* **Deadline steps:** a deadline step with an unknown obligation becomes a search.
* **Duplicates and limits:** duplicates (by `subtask_key`: a search by its query, a
  tool call by its arguments) are dropped, and the list is capped at `MAX_SUBTASKS=4`.
  An empty plan becomes one search on the question.
* **On a replan:** subtasks that already *succeeded* are dropped (same key). If nothing
  new is left, one search for the missing part is made instead.

**Quote-backed claims (`QUOTE_CLAIMS=true`, default).** The synthesizer asks for
`Draft{claims: [Claim{source, quote, text}] (1..8), not_covered}`. The field order makes
the model choose a source and copy a quote before it writes the statement. Then code:
1. A claim whose source is not an evidence label but "not_covered"/"none" is moved to
   `not_covered` (it is a gap, not a claim).
2. `resolve_source` maps the source to an evidence label (exact, or a paragraph of one).
3. `quote_found` requires the quote in that label's text word for word, after removing
   case, punctuation, markdown and plural endings. Each "..."-elided part needs 2+
   words, and the whole quote 3+ words. There is no fuzzy match: one changed word can
   reverse a rule.
4. The answer is rendered as a lead sentence plus bullets, each ending with `[source]`,
   then "Not covered by the sources: …".

If the structured output fails twice or is empty, the free-text `SYNTHESIZER` runs
instead (`claims_fallback`). The verifier gets the claims numbered, each with its quote.
A flagged claim it writes into `missing_evidence` ("3: …") is moved to the unsupported
claims (a repair, not a replan).

**Verifier decision.**
```
problems = invalid citations   (not an evidence label, nor a paragraph of one that
                                exists in that passage's text, e.g. Article 26(2))
         + "no evidence was retrieved"  |  "answer has no citations"
         + fine cap stated as "EUR X or n%" where X is a cap in the evidence but the
           pair is not (catches "EUR 35m or 3%"; a turnover figure is not compared)
         + tool amount not stated   (whole-token match: 60,000,000 / 60 million / €60m,
                                     but not €160 million)
         + tool date not stated     (2 December 2027 / 2 Dec 2027 / December 2, 2027 / ISO)
         + claim n: source is not an evidence label | quote not in the source word for word
         + ungrounded figure: a euro amount, percentage or date in the answer that is in
           no evidence passage, tool output or the question (aiact.grounding;
           0.5% tolerance for rounding; bare numbers such as article numbers and
           years are not figures)
         + tier misattribution: a sentence with exactly one statutory cap pair
           (35m/7%, 15m/3%, 7.5m/1%) whose provisions all belong to another tier
           (Art. 99(3)-(5), 101, 5, 16, 22-24, 26, 31-34, 50); contrasting sentences
           ("not", "unlike", "excluding" ...) are skipped
LLM verdict: unsupported_claims, missing_evidence ("None", "0", "[]" normalised to empty)
grounded = LLM.grounded and no unsupported claims and no missing evidence and no problems
action   = accept   if grounded
         | give_up  if round >= MAX_REVISIONS   (sentences with an ungrounded figure are
                                                removed, "ℹ️ Removed …"; other problems
                                                stay as "⚠️ not verified: …")
         | replan   if missing_evidence
         | repair   otherwise
```
On give-up with claims, a claim is removed if its quote was not found or it states an
ungrounded figure (unless it also carries a tool figure), and the answer is re-rendered
with "ℹ️ Removed N statement(s) …". Without claims:
a sentence with an ungrounded figure is removed, but kept if it also states a tool figure
(the calculated fine or date must stay); the issue is then listed in the caveat.
If the verifier's output is malformed twice, the code checks decide alone and the
answer says that the automatic claim check was unavailable (`llm_checked=false`).

### 5.3 RAG subgraph (`rag_graph`, input `{query}`, output `{query, relevant, retries, grading, trace}`)
| Node | Work | LLM |
|---|---|---|
| `retrieve` | hybrid top-20, plus exact `by_refs` for any `Article N` / `Annex X` named in the query | – |
| `rerank` | cross-encoder → top 5 | – |
| `link_amendments` | AI Act provision → *every chunk* of each Omnibus point that amends it; Omnibus point → first chunk of the provision it amends; marked `linked` | – |
| `grade` | `reranker` (default): keep non-linked passages with logit ≥ `RERANK_FLOOR=1.0` (no score, as with `USE_RERANKER=false`: keep); `llm`: one `Grades` call over all passages; `off`: keep all. Linked passages follow what they are linked to: amendments of a kept provision, and the provision a kept amendment changes, are always kept. | only in `llm` mode |
| `rewrite` | runs if fewer than `MIN_RELEVANT=2` are relevant and `retries < MAX_RAG_RETRIES=1`; `Rewrite{query}` | yes |

When retries are spent with too little evidence, the top 2 passages are returned
flagged `weak`, and the synthesizer marks them "(low relevance)".

### 5.4 Evidence for synthesis (`build_evidence`)
Per search subtask: up to 4 base passages and 4 linked ones, deduplicated by chunk id,
each passed whole (the cap of 1,600 characters is above the 1,500 maximum chunk size),
labelled `[citation] (title)`. Tool results are labelled `[fine_calculator]` and
`[deadline_calculator]` with their explanation text. The labels and their texts feed
the citation check. (An earlier 1,100-character cut removed the inserted Art. 99(6a)
from the evidence; see EVAL_JOURNAL.md.)

### 5.5 Worst-case LLM budget per request
guard 1 + planner 1 + per search (grade 0–2 + rewrite 0–1) + synthesizer 1 + verifier 1,
plus one revision (replan: planner 1 + its searches + synth 1 + verifier 1; or repair:
synth 1 + verifier 1). Each malformed structured output can cost one retry.
* Default mode, typical: 4–5 calls (measured mean 4.8, Run 9).
* `GRADE_MODE=llm`: measured mean 6.2 (Run 7).
* Largest prompts measured: 3,504 tokens (Run 9, verifier), 4,119 (Run 4, grading off).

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
SME/SMC clause; its cap applies where the Commission finds intentional or negligent
infringement, which the explanation states). The turnover must be finite and ≥ 0. The
output contains `max_fine_eur, rule, fixed_cap_eur, turnover_cap_eur, legal_basis[],
explanation`; amounts show cents only when there are any.

### 6.2 `deadline_calculator(obligation, reference_date=None)`
| obligation | date | kind | changed by Omnibus (original) | basis |
|---|---|---|---|---|
| ai_literacy | 2025-02-02 | applies from | wording replaced from 27 Jul 2026 (note) | Art. 113(a) |
| prohibited_practices | 2025-02-02 | applies from | – | Art. 113(a) |
| prohibited_intimate_imagery_csam | 2026-12-02 | applies from | – (new) | Art. 113(a) as amended |
| gpai_models | 2025-08-02 | applies from | – | Art. 113(b) |
| gpai_models_legacy | 2027-08-02 | must comply by | – | Art. 111(3) |
| gpai_fines | 2026-08-02 | applies from | – | Art. 113 (Art. 101 excepted from (b)) |
| governance_and_penalties | 2025-08-02 | applies from | – | Art. 113(b), except Art. 101 (note) |
| notified_bodies | 2025-08-02 | applies from | – | Art. 113(b) |
| transparency | 2026-08-02 | applies from | – | Art. 113 |
| transparency_watermarking_legacy | 2026-12-02 | must comply by | – (new) | Art. 111(4) (Omnibus) |
| high_risk_annex_iii | 2027-12-02 | applies from | yes (2026-08-02) | Art. 113(c)(i) as amended; Chapter III §§1–3 except Art. 6(5) |
| high_risk_annex_i | 2028-08-02 | applies from | yes (2027-08-02) | Art. 113(c)(ii) as amended; same scope |
| high_risk_legacy_public_authorities | 2030-08-02 | must comply by | – | Art. 111(2) |
| large_scale_it_systems | 2030-12-31 | must comply by | – | Art. 111(1) |
| general_application | 2026-08-02 | applies from | – | Art. 113 |

`reference_date` only drives the countdown (`days_remaining`, `status`); the dates
always reflect the law as amended. The output's `kind` is `application_date` or
`compliance_deadline`, and the explanation says "applies from" or "must comply by"
accordingly. Scope limits and legacy rules come in a `note` field.

## 7. API contract

### `GET /health`
`200 {"status":"ok","llm":"ollama:qwen3.5:9b","llm_status":"ok","store":"ok (798 chunks)","grade_mode":"reranker"}`

`503` with `"status":"unavailable"` when the index can't be read; Compose's health
check waits on this. A failed LLM warm-up shows in `llm_status` but does not fail the
check, because the model may come up later.

### `POST /chat`
Request: `{"question": str (3–2000 chars), "today": "YYYY-MM-DD" | null, "grounded": bool | null}`.
`grounded` switches quote-backed claims on or off for this question only; null uses the
`quote_claims` setting. The final event reports the mode used (`"grounded"`). Invalid
input gets FastAPI's `422` JSON (the UI shows it).

Response `200`, `application/x-ndjson`, one event per line (values illustrative):
```json
{"type":"step","t":0.41,"branch":"5c1e09ab","node":"retrieve","graph":"rag","ms":180.2,"llm":[],"detail":{"query":"…","hits":20,"explicit_refs":["Article 6"]}}
{"type":"step","t":2.95,"node":"planner","graph":"main","ms":2510.0,"llm":[{"kind":"structured","schema":"Plan","latency_s":2.5,"prompt_tokens":824,"completion_tokens":71,"prompt_eval_s":0.7,"eval_s":1.8,"load_s":0.0,"overhead_s":0.0,"started_at":1796717212.4,"valid":true}],"detail":{"replan":false,"subtasks":[…]}}
{"type":"final","answer":"…","config_revision":0,"config_changes":[],"citations":["AI Act Annex III(4)","deadline_calculator"],"verdict":{…},"in_scope":true,"plan":[…],"results":[…],"trace":[…],"round":0,"latency_s":14.2}
```
`branch` identifies the parallel subtask a RAG step belongs to (from the LangGraph
namespace; `null` for main-graph steps). On an exception:
`{"type":"error","error":"…","latency_s":…}`. The HTTP status stays 200, because
streaming has already started.

### `GET /config`, `PUT /config`, `POST /config/reset`
Runtime configuration for user testing (`aiact.runtime_config`).
* `GET` returns `{"editable", "settings", "prompts", "fixed"}`:
  * `settings`: per tunable setting, its value, default, type, allowed values or range,
    and help text
  * `prompts`: per prompt (GUARD, PLANNER, REPLAN, GRADER, REWRITER, SYNTHESIZER,
    VERIFIER, REFUSAL), its text, default, purpose, node, and required placeholders
  * `fixed`: start-up values that need a restart (model, collection, embedding models)
* `PUT` body: `{"settings": {name: value}, "prompts": {name: text}}`. Every change is
  validated before any is applied: known names, types, ranges, non-empty prompts, and
  exactly the required `{placeholders}`. It returns `{"changed": [...], ...snapshot}`;
  `422` with the reason, or `403` when `ALLOW_RUNTIME_CONFIG=false`.
* `POST /config/reset` restores all defaults.

Changes are process-wide and in memory, until reset or restart. Each accepted change
publishes a new immutable **revision** (a settings object and a prompt table). `/chat`
binds the live revision to the request through context variables, which LangGraph's
tasks inherit. Every node and parallel branch of that request therefore sees the same
configuration, even if it is changed meanwhile. The `final` event carries
`config_revision` and `config_changes` (the names that differ from the defaults). LLM
clients are cached per (temperature, output caps, ...) combination.

Validation: settings are type-checked strictly (booleans must be true/false, integers
whole, values in range). Prompts that the code formats (PLANNER, REPLAN, SYNTHESIZER)
must contain exactly their placeholders as plain `{name}` fields, and must render;
malformed braces, positional fields, conversions and format specs are rejected. The
other prompts are sent verbatim, so braces are allowed there.

### `GET /guide/`
The HTML documentation (`docs/site/`), static files. `GET /` redirects there.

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
| `ALLOW_RUNTIME_CONFIG` | `true` | allow `PUT /config` and `POST /config/reset` |
| `FEEDBACK_PATH` (UI) | `data/feedback/feedback.jsonl` | Test bench feedback file |
| `API_URL` / `PUBLIC_API_URL` (UI) | `http://localhost:8000` | API address for the UI server / for links in the browser |

## 9. Failure handling

| Failure | Behaviour |
|---|---|
| Malformed structured output | one retry, then a per-node fallback (guard: in scope; planner: one search; grader: keep all; rewriter: original query + "AI Act"; verifier: code checks only, and the answer says so). The failed call stays in the trace with `valid=false`. |
| Tool exception or invalid arguments | caught in `run_subtask`; the subtask result carries `error`; the synthesizer sees "(subtask … failed)" |
| No relevant evidence after a rewrite | top 2 passages returned flagged `weak` |
| Unverifiable answer after the revision budget | returned with an explicit "⚠️ not verified: …" note |
| Ollama unreachable at API start | the API still starts; `/health` shows `llm_status: warm-up failed …`; requests fail with an `error` event |
| Index missing or unreadable | `/health` returns 503; Compose does not start the UI |
| Graph exception | `{"type":"error"}` NDJSON event |

## 10. Performance characteristics (measured; see `docs/LOADTEST.md`)
* **Single request, warm:** p50 13.7 s, max 59.6 s (sequential eval, Run 9).
* **Time split:** LLM decode is the large majority of server time. Prefill runs at
  about 1,000 tok/s, while decode runs at about 35 tok/s. Retrieval + rerank take about
  0.3–0.5 s per search. Tools take under 10 ms.
* **Load test (350 requests, 0 errors):** 1 user p50 15.2 s, 3.09 q/min; 4 users p50
  66.2 s, 3.28 q/min (53 call-seconds of queue + HTTP residual per request); 4 users with 2 Ollama
  slots p50 52.5 s, 3.97 q/min. 97.5% of request time has an LLM call in flight.
* **Throughput:** bounded by Ollama slots. With 1 slot, concurrent requests queue; the
  measured mean latency is consistent with Little's law (73 s predicted, 72.6 s
  measured at 4 users).

## 11. Testing
* `tests/test_parse.py`: corpus completeness (113 articles, 13 annexes, 43 amendment
  points in sequence), amendment targets, Annex III(4) chunk, size bounds, footnote
  stripping, unique chunk ids with annex sections.
* `tests/test_tools.py`: 8 fine cases covering every tier and size rule, invalid
  input, Omnibus dates, countdown.
* `tests/test_graph.py`:
  * graph paths: the full path (all main and RAG nodes visited, amendment joined,
    verifier accepts), refusal path, reranker grading + rewrite loop
  * planning: plan repair, turnover parsing, invented turnover rejected, zero turnover
    kept, subtask identity by arguments
  * matching: whole-token amount/date matching, fine-cap pairs (the "35m or 3%" case),
    citation parsing and paragraph-level validation
  * verifier: replan on missing evidence; "None"-like fields ignored
* `tests/test_graph.py` also checks the deadline tool's kinds ("must comply by") and scope notes.
* `tests/test_runtime_config.py`: runtime prompt and setting changes, strict validation
  (placeholders, malformed braces, conversions, ranges, booleans, whole numbers, unknown
  keys, atomic rejection), reset, a request keeping its revision while the configuration
  changes, `/chat` reporting its revision, 403/422 over HTTP, the docs mount, and the
  Test bench scenario file.
* `tests/test_grounding.py`: figure extraction (amount, percent and date formats; bare
  numbers ignored), the q01 invented threshold, rounding tolerance, sentence removal that
  keeps tool figures, tier misattribution with its non-flag cases (contrast, several
  pairs, no article), the fine tier overview, and the verifier's repair → removal path.
* `tests/test_grounding.py` (claims): verbatim quotes with plurals and elisions, invented
  or reversed quotes rejected, source resolution, rendering, the repair → removal path,
  gap claims moved to "not covered", misfiled verifier flags, the free-text fallback,
  and `quote_claims` off.
* `tests/test_index_versions.py`: rebuilds never delete the live collection before the
  alias switch, and only the superseded version is removed (temporary embedded store;
  skipped without the cached ONNX models).
* `tests/test_graph.py` also covers turnover parsing (the amount tied to turnover
  wording), the stated size assumption, and trimming of cut-off answers.

All 59 tests run with `LLM_BACKEND=dummy`: no model or network, and only the
index-version test uses a (temporary) real store, with the cached embedding models
(`uv run pytest`, about 1 s).

## 12. Security and privacy notes
* No credentials are used. The API and Qdrant have no authentication. Compose
  publishes every port on 127.0.0.1 only; the native commands bind to localhost by
  default.
* `/config` lets anyone who can reach the API change prompts for all users. That fits a
  local test setup; for any shared deployment, set `ALLOW_RUNTIME_CONFIG=false` (or put
  the endpoint behind authentication).
* Test bench feedback (`data/feedback/feedback.jsonl`) stores questions and answers in
  plain text on the machine.
* Questions and answers stay on the machine. Ollama listens on `127.0.0.1` by default,
  and containers reach it via `host.docker.internal`.
* Prompt-injection surface: the only retrieved content is the two official regulation
  texts, which are fixed at build time. User input reaches the LLM only as the
  question.
