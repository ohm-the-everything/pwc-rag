# Design decisions

Why the system is built the way it is, and what each choice was measured against. The
current behaviour is specified in [TECHNICAL_SPEC.md](TECHNICAL_SPEC.md); the original
design note is [DESIGN.md](DESIGN.md). Whether the agent pays for its cost against plain RAG
is measured in [RESULTS.md](RESULTS.md#agent-or-plain-rag-measured).

## Decisions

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
  incremental upserts. Details: [technical spec §3](TECHNICAL_SPEC.md).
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
* **Observability built in.** A `@traced` wrapper records each node's wall time and every
  LLM call's prompt/completion tokens, prefill, decode and residual (queue + HTTP) time.
  The UI and the load-test analysis read the same trace.

## Model choice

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
