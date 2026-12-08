# Load test results

| run | conc. | n | errors | p50 s | p90 s | p95 s | p99 s | max s | first step p50 s | throughput q/min (ok) | LLM calls/req |
|---|---|---|---|---|---|---|---|---|---|---|---|
| c1 | 1 | 50 | 0 | 15.2 | 38.6 | 42.8 | 45.3 | 47.5 | 0.5 | 3.09 | 4.6 |
| c4 | 4 | 100 | 0 | 66.2 | 135.3 | 142.2 | 153.8 | 159.6 | 8.7 | 3.28 | 4.4 |
| c4-llmgrade | 4 | 100 | 0 | 76.3 | 151.1 | 171.0 | 197.2 | 237.4 | 7.9 | 2.83 | 6.4 |
| c4-par2 | 4 | 100 | 0 | 52.5 | 119.7 | 127.1 | 169.8 | 222.1 | 5.8 | 3.97 | 4.3 |

LLM wall share = share of request time with >= 1 LLM call in flight (parallel calls counted once). The per-request seconds below are summed call-seconds (work).

| run | LLM wall share | LLM call-s/req | decode s/req | prefill s/req | queue+HTTP s/req | non-LLM p50 s | decode tok/s | prefill tok/s | RAG retry rate | revision rate |
|---|---|---|---|---|---|---|---|---|---|---|
| c1 | 97.5% | 18.9 | 13.5 | 5.4 | 0.0 | 0.37 | 38 | 1026 | 4% | 30% |
| c4 | 98.9% | 71.8 | 13.0 | 5.3 | 53.3 | 0.66 | 37 | 996 | 7% | 30% |
| c4-llmgrade | 99.1% | 85.2 | 15.2 | 6.0 | 63.7 | 0.68 | 37 | 1012 | 36% | 36% |
| c4-par2 | 98.5% | 59.1 | 25.0 | 4.8 | 29.1 | 0.71 | 20 | 1074 | 9% | 28% |

## c1: LLM calls by step

| step (schema) | calls | mean latency s | mean prompt tok | mean output tok | decode share |
|---|---|---|---|---|---|
| text | 60 | 9.60 | 1693 | 312 | 82% |
| Verdict | 60 | 3.45 | 1939 | 43 | 42% |
| Plan | 59 | 2.22 | 871 | 58 | 67% |
| GuardDecision | 50 | 0.55 | 143 | 10 | 76% |
| Rewrite | 2 | 1.80 | 141 | 69 | 92% |

p50 latency by category: lookup 14.6s, multi_part 37.0s, omnibus 13.8s, out_of_scope 0.5s, tool 22.9s
p50 latency by number of subtasks: 1: 14.0s, 2: 15.3s, 3: 29.9s, 4: 38.4s, 5: 45.1s

## c4: LLM calls by step

| step (schema) | calls | mean latency s | mean prompt tok | mean output tok | decode share |
|---|---|---|---|---|---|
| text | 112 | 22.92 | 1738 | 314 | 35% |
| Verdict | 112 | 17.77 | 1984 | 43 | 8% |
| Plan | 109 | 13.14 | 871 | 66 | 13% |
| GuardDecision | 100 | 11.43 | 144 | 10 | 4% |
| Rewrite | 6 | 8.69 | 97 | 34 | 12% |

p50 latency by category: lookup 62.3s, multi_part 93.1s, omnibus 66.7s, out_of_scope 9.0s, tool 77.4s
p50 latency by number of subtasks: 1: 60.7s, 2: 69.4s, 3: 102.4s, 4: 124.8s, 5: 129.7s

## c4-llmgrade: LLM calls by step

| step (schema) | calls | mean latency s | mean prompt tok | mean output tok | decode share |
|---|---|---|---|---|---|
| text | 117 | 19.75 | 1301 | 314 | 38% |
| Grades | 157 | 11.08 | 1018 | 14 | 6% |
| Verdict | 119 | 14.33 | 1517 | 72 | 16% |
| Plan | 110 | 13.18 | 878 | 66 | 12% |
| GuardDecision | 100 | 9.40 | 144 | 10 | 5% |
| Rewrite | 34 | 10.95 | 82 | 21 | 7% |

p50 latency by category: lookup 94.6s, multi_part 93.1s, omnibus 66.4s, out_of_scope 9.4s, tool 93.6s
p50 latency by number of subtasks: 1: 69.0s, 2: 75.8s, 3: 103.7s, 4: 150.7s, 5: 154.0s

## c4-par2: LLM calls by step

| step (schema) | calls | mean latency s | mean prompt tok | mean output tok | decode share |
|---|---|---|---|---|---|
| text | 110 | 23.39 | 1718 | 319 | 64% |
| Verdict | 111 | 13.25 | 1975 | 63 | 28% |
| Plan | 106 | 10.36 | 872 | 66 | 32% |
| GuardDecision | 100 | 6.99 | 144 | 10 | 9% |
| Rewrite | 8 | 9.13 | 98 | 30 | 18% |

p50 latency by category: lookup 46.9s, multi_part 96.7s, omnibus 50.1s, out_of_scope 5.1s, tool 55.1s
p50 latency by number of subtasks: 1: 45.9s, 2: 52.6s, 3: 74.5s, 4: 111.1s, 5: 120.7s
