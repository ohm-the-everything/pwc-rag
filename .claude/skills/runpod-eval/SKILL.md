---
name: runpod-eval
description: Run this project's eval (or load test) on a rented RunPod GPU instead of the Mac mini - start a pod, run repeated evals, enforce a spend budget, shut it down. Use when the user asks to speed up evals, run repeats, use RunPod/GPU/pod, or check pod cost.
---

# RunPod GPU evals

All pod actions go through `scripts/runpod.sh` (bash). Do not type GraphQL, curl or eval
loops by hand: each of these went wrong at least once when done by hand.

## Rules
- **Budget.** The user set a cap of **USD 25** in total for RunPod work (raised from USD 15 on 2026-12-10) (balance was USD 48.88 on
  2026-12-09). Always start the watchdog before or right after `up`, and run `down` when
  the batch ends. Never leave a pod idle between batches; starting one takes ~3–5 min.
- **Spending money needs the user's go-ahead** for a new batch of work, unless they
  already asked for that batch.
- **Key** lives in `~/.config/runpod/api_key` (chmod 600, outside the repo). Never print
  it, never commit it, never pass it on a command line that gets logged.
- **Compare pod with pod.** On NVIDIA, Ollama serves `qwen3.5:9b` as GGUF Q4_K_M; on the Mac
  mini as MLX NVFP4. Results differ between the two builds. Earlier pod runs used digest
  `56671c2ab938`; `ready` prints the digest, so check it matches.

## Steps
```bash
scripts/runpod.sh status                     # balance, pods (should be none)
scripts/runpod.sh up                         # tries 4090, A6000, L40S (secure), then 4090 community, 3090
scripts/runpod.sh watchdog 15 10800          # run_in_background: stops all pods at $15 or 3 h
scripts/runpod.sh ready <pod-id>             # waits, pulls the model, prints digest, warms it
scripts/runpod.sh eval <pod-id> <prefix> grounded 1 10    # run_in_background; ~1 min per run
scripts/runpod.sh eval <pod-id> <prefix> free-text 1 5
scripts/runpod.sh down                       # terminate everything, show balance
uv run python eval/aggregate_runs.py "grounded=results/agent-<prefix>-grounded-r*.json" \
                                     "free-text=results/agent-<prefix>-free-text-r*.json"
```
`watchdog` and `eval` are long: start them with `run_in_background`, wait for the
completion notification, do not poll. `down` kills the pod used by running evals, so
only call it when they are finished.

## Pitfalls this script handles (do not reintroduce them)
- `rest.runpod.io` is unreachable from this machine; use the GraphQL API (`api.runpod.io/graphql`).
- A GraphQL call is either a query or a mutation: asking for `myself { … }` inside
  `podFindAndDeployOnDemand` fails, and no pod is created.
- `SUPPLY_CONSTRAINT`: a GPU type can be sold out; `up` falls back through a list.
- The pod proxy (`https://<id>-11434.proxy.runpod.net`) returns 403 to Python's default
  user agent; send a normal one (`-A`, or a `User-Agent` header).
- The first request after start loads the model (~100 s); `ready` warms it so the first
  eval questions are not slowed down. `run_eval.py` also warms up before timing.
- zsh does not split `$var` into words: `set -- $spec` gave the eval one argument
  "grounded r2" and nine runs silently used the default mode. The script is bash and
  checks each run's `meta.grounded` against the mode asked for.
- A pod can come up with a GPU that Ollama cannot use: the model then loads on CPU
  (`/api/ps` shows `size_vram: 0`) and an eval crawls. `ready` checks this and fails;
  run `down`, then `up` again. Secure cloud comes first in the GPU list for this reason.
- The account balance updates with a delay of minutes; the watchdog's time limit is the
  backstop.

## After a batch
- Record the batch in `docs/EVAL_JOURNAL.md` (time, hardware, cost, results table from
  `aggregate_runs.py`, anything that went wrong).
- Commit the result files (`eval/results/agent-<prefix>-*.json`).
