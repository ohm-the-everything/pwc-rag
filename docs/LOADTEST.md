# Load test: method, results, bottleneck analysis

> **Two measurement rounds.** Section 2 is the first round (2026-12-08, commit
> 2b00098): service time, queueing, and two optimisations. Section 3 is the second round
> (2026-12-10, commit bd98955, which adds evidence completion and the review fixes): the
> same workload with 1 to 4 parallel decode slots at the model server. Both use the
> free-text writer, the default. Quote-backed claims (`QUOTE_CLAIMS=true`) raise output
> tokens per question from about 400 to about 700; they were not load-tested.
>
> **Also not measured:** the Docker Compose stack under load (all runs were native,
> with embedded Qdrant and the Colima VM stopped); memory use and swap at each slot
> count; open-loop arrivals (every run is closed-loop); and answer quality or
> truncation under load. "Queue + HTTP" is one residual: Ollama does not report queue
> wait separately.

## 1. Method

**System under test.** The FastAPI service (`POST /chat`) running natively on the Mac
mini: Apple M6, 16 GB. Embedded Qdrant, ONNX retrieval models in-process, and Ollama
0.40.21 serving `qwen3.5:9b` on the GPU (MLX runner, flash attention, q8_0 KV cache).
The Colima VM was stopped so its 4 GB reservation would not push the machine into swap.
The API warms up the model and the ONNX sessions before accepting traffic, so all runs
are **warm**; a cold model load adds about 9 s to the first request.

**Workload (`loadtest/run_load.py`).** A seeded (`--seed 7`) mix of templated
questions. Query *i* depends only on (seed, *i*), so the 50-query run is exactly the
first half of the 100-query runs, and all runs are comparable. Each template is filled
with one of 8 AI systems (CV screening, credit scoring, exam proctoring, medical-device
triage, chatbot, emotion recognition, insurance pricing, biometric ID), 6 turnovers and
3 company sizes. Prompts repeat by design, as in an FAQ-like assistant: 30 distinct
prompts in 50 requests, 51 in 100. The system has no answer cache, so a repeat costs the
same as a new question. Shares are sampling probabilities; the 100-query draw has 26
multi-part, 24 lookup, 18 tool, 18 Omnibus and 14 out-of-scope questions.

| category | probability | example |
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
* the agent's own trace: wall time per node, and per LLM call its start time, the prompt
  and completion tokens, prefill, decode, model load and the residual (queueing at
  Ollama + HTTP).

Each run's meta file records the seed, the mix, the number of distinct prompts, start
time, the API's `/health` (model, grading mode) and the Ollama slot count.

**Accounting for parallel branches.** Subtasks run in parallel, so their LLM calls can
overlap. "LLM wall share" is the share of request time with at least one LLM call in
flight (the union of call intervals). Summed call-seconds are reported separately, as
the work done.

**Runs (`loadtest/run_all.sh`).**

| run | queries | concurrency | grading | Ollama slots | question it answers |
|---|---|---|---|---|---|
| `c1` | 50 | 1 | reranker | 1 | service time and where it goes, with no queueing |
| `c4` | 100 | 4 | reranker | 1 | what happens under concurrent load: where does work queue? |
| `c4-llmgrade` | 100 | 4 | LLM | 1 | the effect of optimisation 1 (fewer LLM calls), under load |
| `c4-par2` | 100 | 4 | reranker | **2** | the effect of optimisation 2 (parallel decoding at the model server) |

`loadtest/run_all.sh` starts and checks its own Ollama and API processes for each run
(it refuses to start if something else holds port 8000 or 11434) and restores the
Homebrew Ollama service afterwards.

Analysis: `loadtest/analyze.py` writes `loadtest/results/report.md`, `summary.json`
and the charts used below.

**Limits of the method.** Closed-loop load measures how a fixed user population
behaves as the service slows down. It does not find the arrival rate at which queues
grow without bound; that needs an open-loop test. 50–100 samples make p50/p90
reliable and p99 indicative only. Throughput is reported for successful requests;
attempted throughput is in the meta files. Everything runs on one machine, so the load
generator, API and model share CPU and memory. That reflects a single-node deployment,
but not a scaled-out one.

## 2. Results (2026-12-08, Mac mini M6 16 GB, qwen3.5:9b nvfp4 via Ollama 0.40.21, commit 2b00098)

All 350 requests succeeded (0 errors).

| run | users | n | p50 | p90 | p99 | max | first step p50 | throughput (q/min) | LLM calls/req |
|---|---|---|---|---|---|---|---|---|---|
| `c1` | 1 | 50 | 15.2 s | 38.6 s | 45.3 s | 47.5 s | 0.5 s | 3.09 | 4.6 |
| `c4` | 4 | 100 | 66.2 s | 135.3 s | 153.8 s | 159.6 s | 8.7 s | 3.28 | 4.4 |
| `c4-llmgrade` | 4 | 100 | 76.3 s | 151.1 s | 197.2 s | 237.4 s | 7.9 s | 2.83 | 6.4 |
| `c4-par2` | 4 | 100 | **52.5 s** | 119.7 s | 169.8 s | 222.1 s | 5.8 s | **3.97** | 4.3 |

![latency CDF](../loadtest/results/latency_cdf.png)

### 2.1 Where the time goes (no queueing, `c1`)

| | per request |
|---|---|
| time with an LLM call in flight | **97.5%** of request time |
| LLM work (summed call-seconds) | 18.9 s = decode 13.5 s + prefill 5.4 s |
| everything else (retrieval, rerank, tools, graph, HTTP), p50 | 0.37 s |
| decode / prefill speed | 38 tok/s / 1,026 tok/s |

| LLM step | calls | mean latency | prompt tok | output tok | decode share |
|---|---|---|---|---|---|
| synthesizer (answer text) | 60 | 9.6 s | 1,693 | 312 | 82% |
| verifier (Verdict) | 60 | 3.5 s | 1,939 | 43 | 42% |
| planner (Plan) | 59 | 2.2 s | 871 | 58 | 67% |
| guard | 50 | 0.6 s | 143 | 10 | 76% |

![LLM time breakdown](../loadtest/results/llm_breakdown.png)
![time per node](../loadtest/results/node_time.png)

Latency grows with the number of subtasks: p50 14.0 s with 1 subtask, 29.9 s with 3, and
45.1 s with 5 (a replan adds subtasks). Multi-part questions have p50 37.0 s, and
out-of-scope ones 0.5 s (the guard refuses before any planning).

### 2.2 The bottleneck

**The model server is the only bottleneck. It is a single-slot queue in front of a
decode-bound model.**

1. **Service time is LLM time.** In `c1`, 97.5% of request time has an LLM call in flight.
   The median time outside LLM calls (retrieval, rerank, tools, graph, HTTP) is 0.37 s per
   request. Optimising retrieval (Qdrant, embeddings, rerank) can therefore buy only a few
   per cent.
2. **Within LLM time, decode dominates.** Decode is 13.5 s of 18.9 s. The synthesizer's
   ~312 output tokens alone cost about 8 s, because one output token costs as much as
   about 27 prompt tokens. The verifier is the exception: its call is prefill-heavy (1,939
   prompt tokens for 43 output tokens), because evidence is passed as whole chunks
   (a correctness decision, see TECHNOLOGIES.md).
3. **Under concurrency it becomes queueing.** With 4 users and one Ollama slot,
   throughput hardly moves (3.09 → 3.28 q/min, +6%): the service is already saturated by
   one user. The residual time of LLM calls (call latency minus Ollama's own load,
   prefill and decode times, so queueing plus HTTP) rises from 0.0 to **53.3
   call-seconds per request**, and p50 rises 4.4× (15 s → 66 s). The guard, a 0.6 s call, takes 11.4 s on
   average in `c4`: almost all of that is waiting. The queue is visible as the jump in
   "first step" time from 0.5 s to 8.7 s.
4. **Consistency check (Little's law).** With 4 requests always in the system and 3.28
   q/min, the mean time in the system should be about 4 × 18.3 s ≈ 73 s. The measured
   mean is 72.6 s, so the timings and the throughput are consistent. Little's law does
   not identify the bottleneck by itself; the evidence for that is points 1–3 (97.5% of
   time in LLM calls, decode-dominated calls, a growing queue residual and almost no
   throughput gain).

### 2.3 Optimisations measured

**Optimisation 1: relevance grading by cross-encoder instead of LLM (`c4` vs `c4-llmgrade`).**
LLM grading adds 157 grading calls, and rewrites rise from 6 to 34 (28 more), so about 2
extra LLM calls per request; the RAG retry rate is 36% instead of 7%. Throughput falls 14% (3.28 → 2.83 q/min), p50 rises
by 10 s, and p99 by 43 s. In the eval it also gave fewer fully correct answers (11 vs 13 of
16), so the cross-encoder is the default. Every LLM call removed from the critical path is
worth one queue slot under load.

**Optimisation 2: two parallel decode slots (`OLLAMA_NUM_PARALLEL=2`, `c4-par2` vs `c4`).**
**Measured:**
* Throughput rises **21%** (3.28 → 3.97 q/min) and p50 falls 21% (66 → 52.5 s).
* Delivered output (all completion tokens divided by the run's wall time) rises 26%,
  from 26.4 to 33.2 tok/s.
* The residual (queue + HTTP) per request falls from 53.3 to 29.1 call-seconds.
* Per call, decode speed falls from 37 to 20 tok/s.
* The tail gets worse: p99 rises from 154 s to 170 s and the maximum from 160 s to 222 s.

**Interpretation (hypotheses, not measured separately):**
* Two streams share the machine's decode capacity (likely memory bandwidth), so each is
  slower.
* The net gain comes from overlap: short calls (guard, planner) and prefills run while a
  long synthesizer decode is in progress, instead of waiting behind it.
* The worse tail is consistent with long answers decoding at about half speed.
* Each slot also reserves its own KV cache, which costs memory (not measured here).

**Recommendation (first round):** 2 slots when several users share the machine. The
second round (section 3) measured 1 to 4 slots and also a single user with 2 slots; its
recommendation replaces this one.

### 2.4 Capacity and what would change it

One Mac mini serves about **3–4 questions per minute** (about 200 per hour). At 1 user the
p50 is 15 s; at 4 concurrent users it is 52–66 s. In order of expected effect:

| lever | expected effect | cost / risk |
|---|---|---|
| more model throughput: a GPU server with continuous batching (vLLM, TGI) or several Ollama replicas behind a queue | throughput scales with hardware; the only real fix for concurrency | hardware |
| shorter answers (output cap, terser prompt) | synthesizer time is ~85% decode: 30% fewer tokens ≈ 2.5 s less per request | less detail |
| skip the LLM verifier when the code checks are clean and the answer is a single lookup | −1 call (~3.5 s) for about half the requests | less grounding control |
| a rule-based or small-model guard | −1 queued call per request (the guard waited 11 s under load) | some misrouting |
| answer cache for repeated prompts | the workload repeats prompts (30 distinct of 50), as FAQ-like traffic does | stale answers after a corpus or prompt change; key on index fingerprint + config |
| streaming the answer tokens to the UI | perceived latency, not throughput | none |
| admission control / back-pressure (queue limit, 429) | bounded latency instead of growing queues | rejected requests |

Retrieval is not on this list: it is under 2% of request time.

### 2.5 Reproduce

```bash
bash loadtest/run_all.sh          # about 2 hours on the M6 mini; writes loadtest/results/
uv run python loadtest/analyze.py c1 c4 c4-llmgrade c4-par2
```

## 3. Parallel-slot sweep (2026-12-10, commit bd98955)

**Question.** Section 2 measured 1 and 2 slots (`OLLAMA_NUM_PARALLEL`). How far does the
gain go with more slots, and does a second slot cost a lone user anything?

**Set-up.** The same machine, model and seeded workload as section 2, against the
current code (evidence completion on, reranker grading, free text).
`loadtest/sweep.sh` starts its own Ollama on port 11435 and its own API on port 8010,
with a freshly built index. The six runs ran one after another, 15:47–18:02.
Model digest `d63f830f28d5` (the MLX build, as in section 2). All 500 requests succeeded.

| run | users | slots | n | p50 | p90 | p99 | max | first step p50 | throughput (q/min) |
|---|---|---|---|---|---|---|---|---|---|
| `c1-par1` | 1 | 1 | 50 | 19.3 s | 33.9 s | 45.3 s | 48.5 s | 0.6 s | 2.91 |
| `c1-par2` | 1 | 2 | 50 | 16.4 s | 32.7 s | 38.6 s | 38.8 s | 0.5 s | 3.16 |
| `c4-par1` | 4 | 1 | 100 | 66.0 s | 114.2 s | 139.6 s | 147.4 s | 9.2 s | 3.44 |
| `c4-par2` | 4 | 2 | 100 | 55.3 s | 106.4 s | 133.4 s | 142.1 s | 5.7 s | 3.96 |
| `c4-par3` | 4 | 3 | 100 | 52.9 s | 103.1 s | 138.8 s | 140.3 s | 3.8 s | 4.10 |
| `c4-par4` | 4 | 4 | 100 | **47.4 s** | 111.4 s | 138.0 s | 146.7 s | **1.1 s** | **4.46** |

Where the time goes, per request (summed call-seconds for the LLM columns):

| run | decode | prefill | queue + HTTP | outside LLM calls, p50 | decode speed per call | output delivered (all calls) |
|---|---|---|---|---|---|---|
| `c1-par1` | 13.6 s | 6.4 s | 0.0 s | 0.53 s | 40 tok/s | 26.4 tok/s |
| `c1-par2` | 12.6 s | 5.9 s | 0.0 s | 0.42 s | 41 tok/s | 26.8 tok/s |
| `c4-par1` | 12.0 s | 5.5 s | 50.6 s | 0.71 s | 39 tok/s | 26.7 tok/s |
| `c4-par2` | 24.0 s | 5.6 s | 28.4 s | 0.87 s | 21 tok/s | 32.8 tok/s |
| `c4-par3` | 36.8 s | 6.0 s | 13.6 s | 0.92 s | 14 tok/s | 34.2 tok/s |
| `c4-par4` | 44.0 s | 6.5 s | 1.2 s | 0.87 s | 11 tok/s | 36.9 tok/s |

"Output delivered" is all completion tokens of the run divided by its wall time: the
machine's total decode rate. Full tables per LLM step: `loadtest/results/sweep/report.md`.

**Findings.**
1. **More slots move waiting time into decoding, and the total decode rate rises a
   little.** At 4 users, going from 1 to 4 slots cuts the queue time from 50.6 to 1.2
   call-seconds per request. Each call then decodes more slowly (39 → 11 tok/s), because
   the parallel streams share the machine's decode capacity. The total decode rate still
   rises 38% (26.7 → 36.9 tok/s): decoding several streams at once uses the hardware
   better than one stream. That is the whole gain: throughput +30% (3.44 → 4.46 q/min),
   p50 −28% (66.0 → 47.4 s).
2. **Diminishing returns.** The steps are +15%, +4% and +9% in throughput for the 2nd,
   3rd and 4th slot. One run per setting cannot separate the 3rd from the 4th slot; both
   beat 1 and 2 slots.
3. **Short calls profit most.** Under one slot the guard (a 0.6 s call) waited 11.8 s on
   average behind long answers; with 4 slots it takes 1.7 s. That is why the first
   visible step comes after 1.1 s instead of 9.2 s.
4. **The tail does not improve.** p99 stays at 133–140 s for every slot count. The
   slowest requests are long multi-part answers whose own decoding slows down when it is
   shared: the synthesizer call takes 24 s with 1 slot and 34 s with 4.
5. **One user was 1.6 s faster with 2 slots, but not because calls overlapped.**
   Paired by question (the same 50 questions in the same order), the 2-slot run is
   1.6 s faster per request on average, 95% CI [−2.8 s, −0.5 s], faster for 33 of 50
   questions; p50 19.3 → 16.4 s. The traces show that the second slot was almost never
   used: in `c1-par1` no two LLM calls of a request overlapped, and in `c1-par2` one
   pair did, for 4 ms. With reranker grading, a search subtask makes no LLM call (only
   the rare query rewrite does), so parallel subtasks have nothing to overlap at the
   model server. The difference comes from the answers taking different paths: the
   verifier sent 16 answers back for revision in `c1-par1` and 12 in `c1-par2`, and
   there were 6 query rewrites against 5. Five requests that needed fewer LLM calls in
   the 2-slot run (4 instead of 5 or 6) account for −1.17 s of the −1.59 s mean
   difference; the other 45 requests, with the same calls, were 0.47 s faster on
   average, a difference these data do not explain. This is run-to-run variation in the
   verifier's decisions, not an effect of the slot count. One run per setting cannot
   separate the two; repeated runs would be needed.
6. **Nothing outside the model moved.** Time outside LLM calls stays below 1 s per
   request at the median in all runs (0.4–0.9 s). The bottleneck is still the model
   server: 97–99% of request time has an LLM call in flight.

**Recommendation.** For several concurrent users, run Ollama with 4 slots on this
machine (`OLLAMA_NUM_PARALLEL=4`): the best of the settings measured at 4 users, with no
worse tail. For a single user the slot count makes no measured difference: one user was
measured at 1 and 2 slots only, and the difference between them is not caused by the
slots (finding 5). The cost is memory: each slot reserves its own KV cache (8k tokens,
q8_0). Memory use and swap were not measured at any slot count, and the runs were made
with the 4 GB Colima VM stopped, so it is not known whether 4 slots fit next to the
Docker Compose stack (Mode B). The 16 GB machine ran all four settings natively without
errors.

**Comparison with the first round.** At 1 slot the current code is slower for one user
(p50 19.3 s against 15.2 s) and about as fast under load (66.0 s against 66.2 s). Its
answer prompts are longer (1,926 against 1,693 tokens, mostly from evidence
completion) and so is its output (342 against 312 tokens). These are different runs on
different days, not a controlled comparison.

**Caveat.** Between 16:15 and 16:21, during `c4-par1`, the pod A/B evaluation started on
the same Mac (retrieval for 8 parallel questions, two index builds), then was stopped
until the sweep ended. Its LLM calls went to a rented GPU, not to this machine. Over the whole run, the time
outside LLM calls in `c4-par1` (0.71 s at the median) is no higher than in the other
4-user runs (0.87–0.92 s). Inside the overlap, though, it was higher: the 22 requests
that were in flight between 16:15 and 16:21 had a median of 0.85 s outside LLM calls
(maximum 3.40 s), against 0.68 s (maximum 1.92 s) for the other 78. The model server
itself was not shared, so the effect on throughput is likely small, but `c4-par1`, the
1-slot baseline of every 4-user comparison above, was not re-run on an idle machine.

**Reproduce:** `bash loadtest/sweep.sh` (about 2.3 hours), then
`LOADTEST_RESULTS=loadtest/results/sweep uv run python loadtest/analyze.py c1-par1 c1-par2 c4-par1 c4-par2 c4-par3 c4-par4`.

