# Load test results

| run | conc. | n | errors | p50 s | p90 s | p95 s | p99 s | max s | first step p50 s | throughput q/min (ok) | LLM calls/req |
|---|---|---|---|---|---|---|---|---|---|---|---|
| c1-par1 | 1 | 50 | 0 | 19.3 | 33.9 | 39.6 | 45.3 | 48.5 | 0.6 | 2.91 | 4.6 |
| c1-par2 | 1 | 50 | 0 | 16.4 | 32.7 | 37.0 | 38.6 | 38.8 | 0.5 | 3.16 | 4.4 |
| c4-par1 | 4 | 100 | 0 | 66.0 | 114.2 | 121.6 | 139.6 | 147.4 | 9.2 | 3.44 | 4.1 |
| c4-par2 | 4 | 100 | 0 | 55.3 | 106.4 | 120.4 | 133.4 | 142.1 | 5.7 | 3.96 | 4.1 |
| c4-par3 | 4 | 100 | 0 | 52.9 | 103.1 | 109.8 | 138.8 | 140.3 | 3.8 | 4.10 | 4.2 |
| c4-par4 | 4 | 100 | 0 | 47.4 | 111.4 | 124.9 | 138.0 | 146.7 | 1.1 | 4.46 | 4.1 |

LLM wall share = share of request time with >= 1 LLM call in flight (parallel calls counted once). The per-request seconds below are summed call-seconds (work).

| run | LLM wall share | LLM call-s/req | decode s/req | prefill s/req | queue+HTTP s/req | non-LLM p50 s | decode tok/s | prefill tok/s | RAG retry rate | revision rate |
|---|---|---|---|---|---|---|---|---|---|---|
| c1-par1 | 97.2% | 20.0 | 13.6 | 6.4 | 0.0 | 0.53 | 40 | 946 | 13% | 35% |
| c1-par2 | 97.4% | 18.5 | 12.6 | 5.9 | 0.0 | 0.42 | 41 | 965 | 11% | 26% |
| c4-par1 | 98.9% | 68.3 | 12.0 | 5.5 | 50.6 | 0.71 | 39 | 957 | 8% | 23% |
| c4-par2 | 97.5% | 58.2 | 24.0 | 5.6 | 28.4 | 0.87 | 21 | 957 | 12% | 24% |
| c4-par3 | 98.2% | 56.5 | 36.8 | 6.0 | 13.6 | 0.92 | 14 | 943 | 9% | 30% |
| c4-par4 | 97.9% | 51.9 | 44.0 | 6.5 | 1.2 | 0.87 | 11 | 834 | 9% | 27% |

## c1-par1: LLM calls by step

| step (schema) | calls | mean latency s | mean prompt tok | mean output tok | decode share |
|---|---|---|---|---|---|
| text | 62 | 10.32 | 1926 | 342 | 80% |
| Verdict | 62 | 3.37 | 2134 | 39 | 32% |
| Plan | 48 | 2.45 | 882 | 61 | 65% |
| GuardDecision | 50 | 0.61 | 143 | 10 | 76% |
| Rewrite | 6 | 0.73 | 82 | 16 | 85% |

p50 latency by category: lookup 17.4s, multi_part 24.3s, omnibus 15.7s, out_of_scope 0.5s, tool 23.0s
p50 latency by number of subtasks: 1: 14.3s, 2: 29.3s, 3: 16.4s, 4: 20.9s, 5: 36.1s

## c1-par2: LLM calls by step

| step (schema) | calls | mean latency s | mean prompt tok | mean output tok | decode share |
|---|---|---|---|---|---|
| text | 58 | 10.18 | 1913 | 340 | 80% |
| Verdict | 58 | 3.24 | 2143 | 38 | 31% |
| Plan | 48 | 2.40 | 882 | 63 | 65% |
| GuardDecision | 50 | 0.56 | 143 | 10 | 74% |
| Rewrite | 5 | 0.72 | 83 | 17 | 85% |

p50 latency by category: lookup 14.2s, multi_part 21.9s, omnibus 14.8s, out_of_scope 0.5s, tool 16.4s
p50 latency by number of subtasks: 1: 14.2s, 2: 23.0s, 3: 16.3s, 4: 21.9s, 5: 35.1s

## c4-par1: LLM calls by step

| step (schema) | calls | mean latency s | mean prompt tok | mean output tok | decode share |
|---|---|---|---|---|---|
| text | 106 | 24.12 | 1915 | 339 | 35% |
| Verdict | 106 | 16.56 | 2145 | 33 | 5% |
| Plan | 88 | 14.03 | 881 | 69 | 13% |
| GuardDecision | 100 | 11.84 | 144 | 10 | 4% |
| Rewrite | 7 | 14.13 | 83 | 17 | 5% |

p50 latency by category: lookup 62.9s, multi_part 86.2s, omnibus 73.8s, out_of_scope 6.3s, tool 81.6s
p50 latency by number of subtasks: 1: 59.8s, 2: 92.1s, 3: 65.1s, 4: 86.2s, 5: 62.9s, 6: 107.6s

## c4-par2: LLM calls by step

| step (schema) | calls | mean latency s | mean prompt tok | mean output tok | decode share |
|---|---|---|---|---|---|
| text | 107 | 26.40 | 1949 | 360 | 64% |
| Verdict | 107 | 12.65 | 2184 | 37 | 16% |
| Plan | 88 | 9.77 | 882 | 68 | 35% |
| GuardDecision | 100 | 6.80 | 144 | 10 | 10% |
| Rewrite | 10 | 9.85 | 83 | 18 | 12% |

p50 latency by category: lookup 54.2s, multi_part 72.5s, omnibus 59.8s, out_of_scope 4.8s, tool 56.0s
p50 latency by number of subtasks: 1: 48.6s, 2: 66.5s, 3: 51.5s, 4: 67.4s, 5: 90.9s

## c4-par3: LLM calls by step

| step (schema) | calls | mean latency s | mean prompt tok | mean output tok | decode share |
|---|---|---|---|---|---|
| text | 112 | 30.01 | 1996 | 346 | 82% |
| Verdict | 112 | 9.13 | 2208 | 36 | 33% |
| Plan | 88 | 8.85 | 881 | 71 | 60% |
| GuardDecision | 100 | 4.35 | 144 | 10 | 23% |
| Rewrite | 8 | 6.89 | 83 | 18 | 17% |

p50 latency by category: lookup 52.9s, multi_part 72.3s, omnibus 49.1s, out_of_scope 2.9s, tool 48.9s
p50 latency by number of subtasks: 1: 42.2s, 2: 86.0s, 3: 47.0s, 4: 69.0s, 5: 98.4s

## c4-par4: LLM calls by step

| step (schema) | calls | mean latency s | mean prompt tok | mean output tok | decode share |
|---|---|---|---|---|---|
| text | 109 | 34.02 | 1957 | 357 | 92% |
| Verdict | 109 | 5.95 | 2178 | 34 | 48% |
| Plan | 87 | 7.39 | 880 | 68 | 87% |
| GuardDecision | 100 | 1.70 | 144 | 10 | 68% |
| Rewrite | 8 | 2.06 | 82 | 18 | 76% |

p50 latency by category: lookup 53.7s, multi_part 62.0s, omnibus 46.2s, out_of_scope 1.3s, tool 48.7s
p50 latency by number of subtasks: 1: 35.6s, 2: 65.3s, 3: 46.3s, 4: 60.7s, 5: 63.1s
