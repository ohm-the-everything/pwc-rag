# Load test: method, results, bottleneck analysis

## 1. Method

**System under test.** The FastAPI service (`POST /chat`) running natively on the Mac
mini: Apple M6, 16 GB. Embedded Qdrant, ONNX retrieval models in-process, and Ollama
0.40.21 serving `qwen3.5:9b` on the GPU (MLX runner, flash attention, q8_0 KV cache).
The Colima VM was stopped so its 4 GB reservation would not push the machine into swap.
The API warms up the model and the ONNX sessions before accepting traffic, so all runs
are **warm**; a cold model load adds about 9 s to the first request.

**Workload (`loadtest/run_load.py`).** A seeded (`--seed 7`) mix of templated questions,
so runs are comparable and not cache-friendly. Each template is filled with one of 8 AI
systems (CV screening, credit scoring, exam proctoring, medical-device triage,
chatbot, emotion recognition, insurance pricing, biometric ID), 6 turnovers and 3
company sizes:

| category | share | example |
|---|---|---|
| multi_part | 30% | "We provide a credit-scoring model… Is it high-risk, from when must we comply, and what is our maximum fine at €800m turnover? We are an SME." |
| lookup | 30% | "What transparency obligations apply to a customer-service chatbot?" |
| tool | 15% | "When do the obligations for high-risk AI systems listed in Annex III apply?" |
| omnibus | 15% | "How did the Digital Omnibus change the deadlines for high-risk AI systems?" |
| out_of_scope | 10% | "Write a haiku about autumn." |

**Closed-loop load.** `N` virtual users (the concurrency) each send a request, read the
NDJSON stream to its final event, and send the next. Per request we record:
* time to the first streamed step (perceived responsiveness)
* end-to-end latency, route (in scope or refused), number of subtasks, RAG retries and
  verifier revisions
* the agent's own trace: wall time per node, and per LLM call the prompt and completion
  tokens, prefill, decode, model load and the residual (queueing at Ollama + HTTP).

**Runs (`loadtest/run_all.sh`).**

| run | queries | concurrency | grading | Ollama slots | question it answers |
|---|---|---|---|---|---|
| `c1` | 50 | 1 | reranker | 1 | service time and where it goes, with no queueing |
| `c4` | 100 | 4 | reranker | 1 | what happens under concurrent load: where does work queue? |
| `c4-llmgrade` | 100 | 4 | LLM | 1 | the effect of optimisation 1 (fewer LLM calls), under load |
| `c4-par2` | 100 | 4 | reranker | **2** | the effect of optimisation 2 (parallel decoding at the model server) |

Analysis: `loadtest/analyze.py` writes `loadtest/results/report.md`, `summary.json`
and the charts used below.

**Limits of the method.** Closed-loop load measures how a fixed user population
behaves as the service slows down. It does not find the arrival rate at which queues
grow without bound; that needs an open-loop test. 50–100 samples make p50/p90
reliable and p99 indicative only. Everything runs on one machine, so the load
generator, API and model share CPU and memory. That reflects a single-node deployment,
but not a scaled-out one.

RESULTS_PLACEHOLDER
