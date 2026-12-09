# Research: RAG architecture changes for this system (2026-12-09)

A literature review done by a research agent on 2026-12-09, aimed at the measured failure
modes in `docs/EVAL_JOURNAL.md`. **Status: reading notes, not results.** Sources are paper
abstracts, model cards and docs; none of it is tested on our questions yet, and two of the
strongest legal sources (StrucChunk, Semantic Breadcrumbs) are single 2026 papers without
replication. Every recommendation needs an A/B run on our eval before it counts.

Failure modes referred to below: (1) retrieval misses from planner query variance (q05, q10);
(2) quote-backed claims drop qualifiers (q13); (3) list items read out of context, lead-in in
another chunk (q02); (4) long enumerations split across chunks (Art. 5); (5) structured claims
less accurate than free text on a 9B model; (6) small eval set, keyword rubric.

## Ranked recommendations

| # | Change | Targets | Evidence (as reported) | Effort |
|---|---|---|---|---|
| 1 | **Structure-aware chunks**: one chunk per paragraph/point/sub-point, a deterministic breadcrumb ("AI Act › Art. 5(1)(h)") and the list lead-in prefixed to each chunk; return the parent paragraph | 3, 4, partly 1 | StrucChunk ([arXiv 2610.26313](https://arxiv.org/abs/2610.26313)): Recall@5 0.557 → 0.804 on Indian criminal procedure law, 88% of the gain from chunking; 0.868 on GDPR. Semantic Breadcrumbs ([Applied Sciences, Oct 2026](https://www.mdpi.com/2076-3417/16/21/10617)): 91.35% vs 55.77% on list-to-rule legal questions. Anthropic contextual retrieval ([Sep 2024](https://www.anthropic.com/research/contextual-retrieval)): −49% top-20 failures (−67% with reranking), in-house | M |
| 2 | **Deterministic query layer**: always search with the user's question too; regex references ("Article 99", "Annex III") fetched by filter; match against article headings (Art. 100's heading names Union institutions); fuse with RRF (Qdrant prefetch); planner at temperature 0 with a seed | 1 | DMQR-RAG ([arXiv 2411.13154](https://arxiv.org/abs/2411.13154)): diverse rewrites beat single rewrites and RAG-Fusion; heading/reference lookup itself has no benchmark | S |
| 3 | **Free text first, attribution second**: write freely, then map each sentence to a quote mostly deterministically | 5, 2 | Format restrictions reduce reasoning ([arXiv 2408.02442](https://arxiv.org/abs/2408.02442); disputed by [dottxt](https://blog.dottxt.ai/say-what-you-mean.html)); CRANE ([arXiv 2502.09061](https://arxiv.org/abs/2502.09061)) up to +10% by alternating free and constrained decoding; our own 13.5 vs 15.4 of 16 | S–M |
| 4 | **NLI claim check** (MiniCheck-Flan-T5-L 0.8B on CPU, or Bespoke-MiniCheck-7B) on (breadcrumb + lead-in + quote, sentence), plus the rule-based qualifier check | 2, 3 | LLM-AggreFact balanced accuracy: Bespoke-MiniCheck-7B 77.4, MiniCheck-FT5 75.0 ([leaderboard](https://llm-aggrefact.github.io/)); LLMs overgeneralise scope in 26–73% of summaries ([Peters & Chin-Yee 2025](https://pubmed.ncbi.nlm.nih.gov/40309181/)); no benchmark for dropped qualifiers | M |
| 5 | **Enumerations from the document tree**: "list all X" fetches every child of Art. 5(1) (and amendments) in order | 4 | Breadcrumbs paper: whole-annex expansion matched breadcrumbs at 2.6× the context | S |
| 6 | **Reranker A/B on our own set** (bge-reranker-v2-m3, Qwen3-Reranker-0.6B, mxbai-rerank-v2; jina v3 is CC-BY-NC) | 1 | BEIR only; in LegalBench-RAG ([arXiv 2408.10343](https://arxiv.org/html/2408.10343v1)) a general reranker made results worse | S |
| 7 | **Embedding bake-off** guided by MLEB ([arXiv 2510.19365](https://arxiv.org/html/2510.19365v1)) | 1 | Legal RAG Bench ([arXiv 2603.01710](https://arxiv.org/abs/2603.01710)): a better embedder +34 retrieval accuracy, +17.5 correctness; many "hallucinations" were retrieval failures | M |
| 8 | **Sufficient-context gate** before writing: re-retrieve or abstain when the deciding provision is missing | 1 | [Joren et al., ICLR 2025](https://openreview.net/forum?id=Jjr2Odj8DJ): up to +10% accuracy on answered questions | S |
| 9 | **Smaller, cleaner evidence** (fewer chunks, deduplicated parents) | 3, 5 | [arXiv 2603.11513](https://arxiv.org/abs/2603.11513), ≤8B 2024-era models: context often hurt; directional only | S |
| 10 | Optional ColBERT-style multivector reranking in Qdrant | 1 | No legal evidence found | M |

## Evaluation upgrades
- Separate retrieval from answering: gold provision IDs per question; report recall@k and a
  "deciding provision hit rate".
- Grow to 60–100 questions on held-out articles, with 3 paraphrases each (measures planner
  variance), and targeted families: exception lists, scope qualifiers, complete enumerations,
  Art. 99/100/101, Omnibus-amended provisions, refusals.
- Claim-level scoring: required claims, "qualifier preserved", "enumeration completeness";
  keep keywords as a smoke test.
- Statistics ([Miller, arXiv 2411.00640](https://arxiv.org/abs/2411.00640)): paired comparisons
  per question, errors clustered by question family. With 18 questions at ~90%, question
  sampling alone gives ~7 points of standard error, more than run-to-run noise. With run SD
  ≈ 0.6, about 5 runs per arm detect a 1-question difference, about 20 a 0.5-question one.
- Validate any local judge (RAGAS, MiniCheck) against ~50 human labels (Cohen's κ) first.

## Not recommended (yet)
- GraphRAG / LightRAG / HippoRAG 2 / RAPTOR: the statute's cross-references are explicit,
  StrucChunk's cross-reference augmentation added only +2.3%, and 9B-written summary nodes
  paraphrase away the qualifiers we already lose ([arXiv 2502.11371](https://arxiv.org/abs/2502.11371)).
- A generic reranker swap without in-domain testing (made LegalBench-RAG worse).
- Strict JSON / constrained decoding on the reasoning or answer step.
- More self-reflection loops on a prompted 9B model (Self-RAG needs fine-tuning, Adaptive-RAG a
  trained classifier, Search-R1 RL); they mainly add variance.
- HyDE as the only query; late chunking; proprietary legal embedders (paid API); an LLM judge
  or HHEM as the only metric ([Verify with Caution, ACL Findings 2025](https://aclanthology.org/anthology-files/anthology-files/pdf/findings/2025.findings-acl.1175.pdf)).

## Open questions
CPU latency of MiniCheck-FT5; granite-guardian groundedness numbers; legal-domain numbers for
ColBERT and the rerankers; licences of Bespoke-MiniCheck-7B (commercial use via Bespoke Labs)
and jina rerankers (non-commercial).
