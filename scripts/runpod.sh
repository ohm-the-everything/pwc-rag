#!/bin/bash
# RunPod control for GPU eval runs. Every step that went wrong by hand is scripted here.
#
#   scripts/runpod.sh status                 balance, spend rate, pods
#   scripts/runpod.sh up                     deploy an Ollama pod (GPU fallback list), print its URL
#   scripts/runpod.sh ready <pod-id>         wait for Ollama, pull the model, print its digest
#   scripts/runpod.sh eval <pod-id> <prefix> <grounded|free-text> <first> <last> [concurrency] [questions.yaml]
#     Arms are environment variables read by the eval, e.g. RERANK_FLOOR=-2 (see docs/AB_PLAN.md);
#     EVAL_ROOT=<checkout> runs that checkout's eval/run_eval.py (results land in its eval/results);
#     the run's settings are recorded in each result's meta.
#                                            repeated eval runs; checks each run used the mode
#   scripts/runpod.sh watchdog [budget-usd] [max-seconds]
#                                            terminate all pods at the budget or time limit
#   scripts/runpod.sh down                   terminate every pod of the account
#   scripts/runpod.sh down-one <pod-id>      terminate one pod
#   scripts/runpod.sh gpus [filter]          GPU types and prices (e.g. gpus h200)
# OLLAMA_PARALLEL=<n> (default 8) sets the pod's parallel slots; the pod's context is 8k,
# the size the evals request (a larger default context with many slots can push the
# model off the GPU).
#
# Key: ~/.config/runpod/api_key (chmod 600, outside the repo). API: GraphQL only; the REST
# host (rest.runpod.io) is not reachable from this machine.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KEY_FILE="${RUNPOD_KEY_FILE:-$HOME/.config/runpod/api_key}"
API=https://api.runpod.io/graphql
MODEL="${MODEL:-qwen3.5:9b}"
# cheapest suitable first; the model needs ~7 GB VRAM, 8 parallel slots fit in 24 GB
# secure cloud first: a community 4090 once ran the model on CPU (size_vram 0)
GPUS="${GPUS:-SECURE:NVIDIA GeForce RTX 4090,SECURE:NVIDIA RTX A6000,SECURE:NVIDIA L40S,COMMUNITY:NVIDIA GeForce RTX 4090,SECURE:NVIDIA GeForce RTX 3090}"
STATE_DIR="${STATE_DIR:-$HOME/.config/runpod}"
UA="eval-client/1.0"  # the pod proxy (Cloudflare) rejects Python's default user agent

die() { echo "error: $*" >&2; exit 1; }
[ -r "$KEY_FILE" ] || die "no API key at $KEY_FILE (save it with: pbpaste | tr -d '[:space:]' > $KEY_FILE; chmod 600 $KEY_FILE)"

gql() {  # gql '<graphql>' -> JSON; the bearer header travels only over stdin
  local payload
  payload=$(python3 -c 'import json,sys; print(json.dumps({"query": sys.argv[1]}))' "$1") || return
  printf 'Authorization: Bearer %s\n' "$(<"$KEY_FILE")" | \
    curl -sS --fail-with-body -m 60 -H "Content-Type: application/json" -H @- "$API" -d "$payload"
}
jget() { python3 -c "import json,sys; d=json.load(sys.stdin); print(eval(sys.argv[1]))" "$1"; }
url() { echo "https://$1-11434.proxy.runpod.net"; }

cmd_status() {
  gql '{ myself { clientBalance currentSpendPerHr pods { id name desiredStatus costPerHr machine { gpuDisplayName } } } }' \
    | jget '"balance=%.2f spend/h=%.2f pods=%s" % (d["data"]["myself"]["clientBalance"], d["data"]["myself"]["currentSpendPerHr"], [(p["id"], p["machine"]["gpuDisplayName"] if p.get("machine") else None, p["costPerHr"], p["desiredStatus"]) for p in d["data"]["myself"]["pods"]])'
}

cmd_up() {
  local IFS=','
  for spec in $GPUS; do
    local cloud="${spec%%:*}" gpu="${spec#*:}"
    local r
    r=$(gql "mutation { podFindAndDeployOnDemand(input: { cloudType: $cloud, gpuCount: 1, gpuTypeId: \"$gpu\", name: \"aiact-eval-ollama\", imageName: \"ollama/ollama:latest\", containerDiskInGb: 30, volumeInGb: 0, ports: \"11434/http\", env: [{key:\"OLLAMA_HOST\",value:\"0.0.0.0\"},{key:\"OLLAMA_NUM_PARALLEL\",value:\"${OLLAMA_PARALLEL:-8}\"},{key:\"OLLAMA_KEEP_ALIVE\",value:\"60m\"},{key:\"OLLAMA_CONTEXT_LENGTH\",value:\"8192\"}] }) { id costPerHr machine { gpuDisplayName } } }")
    if echo "$r" | grep -q '"id"'; then
      local id; id=$(echo "$r" | jget 'd["data"]["podFindAndDeployOnDemand"]["id"]')
      echo "$r" | jget '"deployed %s on %s at $%s/h" % (d["data"]["podFindAndDeployOnDemand"]["id"], d["data"]["podFindAndDeployOnDemand"]["machine"]["gpuDisplayName"], d["data"]["podFindAndDeployOnDemand"]["costPerHr"])'
      echo "$id" > "$STATE_DIR/current_pod"
      echo "url: $(url "$id")"
      echo "next: scripts/runpod.sh watchdog (in the background), then scripts/runpod.sh ready $id"
      return 0
    fi
    echo "  $cloud $gpu: $(echo "$r" | jget 'd.get("errors",[{}])[0].get("message","?")' 2>/dev/null || echo "$r")" >&2
  done
  die "no GPU available from the list; try later or set GPUS"
}

cmd_ready() {
  local id="${1:?pod id}" u; u=$(url "$id")
  for _ in $(seq 1 60); do
    curl -s -m 10 -A "$UA" "$u/api/version" | grep -q version && break; sleep 10
  done
  curl -s -m 10 -A "$UA" "$u/api/version" | grep -q version || die "Ollama not up after 10 min"
  echo "ollama $(curl -s -A "$UA" "$u/api/version")"
  curl -s -m 1200 -A "$UA" "$u/api/pull" -d "{\"model\":\"$MODEL\",\"stream\":false}" | grep -q success \
    || die "model pull failed"
  curl -s -A "$UA" "$u/api/tags" | jget '"; ".join(m["name"]+" "+m["digest"][:12] for m in d["models"])'
  echo "(earlier pod runs used digest 56671c2ab938, GGUF Q4_K_M; the Mac mini serves MLX NVFP4: compare pod with pod)"
  # load the model now so the first eval question does not carry the ~100 s cold start
  curl -s -m 300 -A "$UA" "$u/api/generate" -d "{\"model\":\"$MODEL\",\"prompt\":\"OK\",\"stream\":false,\"options\":{\"num_predict\":1}}" >/dev/null
  # the model must sit in GPU memory: a pod whose driver Ollama cannot use runs on CPU,
  # 10-50x slower (2026-12-09, community 4090)
  local vram
  vram=$(curl -s -A "$UA" "$u/api/ps" | jget 'sum(m.get("size_vram", 0) for m in d["models"])')
  [ "$vram" -gt 0 ] || die "model loaded on CPU (size_vram 0): run 'down' and 'up' for another machine"
  echo "ready: $u (model in GPU memory: $(( vram / 1000000 )) MB)"
}

cmd_eval() {
  local id="${1:?pod id}" prefix="${2:?tag prefix}" mode="${3:?grounded|free-text}"
  local first="${4:?first run}" last="${5:?last run}" conc="${6:-8}" questions="${7:-eval/questions.yaml}"
  [[ "$mode" == grounded || "$mode" == free-text ]] || die "mode must be grounded or free-text"
  local eval_mode="${EVAL_MODE:-agent}"
  [[ "$eval_mode" == agent || "$eval_mode" == baseline ]] || die "EVAL_MODE must be agent or baseline"
  local gpu
  gpu=$(gql '{ myself { pods { id machine { gpuDisplayName } } } }' \
        | jget "next((p['machine']['gpuDisplayName'] for p in d['data']['myself']['pods'] if p['id']=='$id'), '?')")
  # EVAL_ROOT: run another checkout's eval (A/B "before" worktree) with this wrapper
  cd "${EVAL_ROOT:-$ROOT}"
  export OLLAMA_BASE_URL; OLLAMA_BASE_URL=$(url "$id")
  export EVAL_HARDWARE="RunPod $gpu, Ollama, $MODEL GGUF"
  for r in $(seq "$first" "$last"); do
    local tag="${prefix}-${mode}-r${r}" t0; t0=$(date +%s)
    uv run python eval/run_eval.py "$eval_mode" "--${mode}" --concurrency "$conc" --tag "$tag" \
      --questions "$questions" \
      > "$STATE_DIR/${tag}.log" 2>&1 || { echo "$tag FAILED, see $STATE_DIR/${tag}.log"; continue; }
    python3 - "$tag" "$mode" "$(( $(date +%s) - t0 ))" "$questions" "$eval_mode" <<'PY'
import json, sys
from pathlib import Path
tag, mode, secs, questions, eval_mode = sys.argv[1:]
# run_eval.py names non-default question sets <eval_mode>-<stem>-<tag>.json
q = Path(questions)
dataset = "" if q.resolve() == Path("eval/questions.yaml").resolve() else f"-{q.stem}"
d = json.load(open(f"eval/results/{eval_mode}{dataset}-{tag}.json"))
grounded = d["meta"].get("grounded")
ok = True if eval_mode == "baseline" and grounded is None else grounded == (mode == "grounded")  # the run really used the mode asked for
s = d["summary"]
print(f"{tag} {secs}s mode_ok={ok} correct={s['fully_correct_n']}/{s['n_in_scope']} errors={s['errors']}")
if not ok:
    sys.exit("MODE MISMATCH: stop and investigate")
PY
  done
}

pod_reply() {  # validate GraphQL and payload shape; errors must never mean "no pods"
  python3 -c '
import json, math, re, sys
d = json.load(sys.stdin)
assert isinstance(d, dict) and not d.get("errors"), "GraphQL error"
data = d["data"]
assert isinstance(data, dict), "missing GraphQL data"
mode = sys.argv[1]
if mode == "terminated":
    assert "podTerminate" in data and data["podTerminate"] is not False, "termination failed"
elif mode == "balance":
    balance = data["myself"]["clientBalance"]
    assert type(balance) in (int, float) and math.isfinite(balance), "invalid balance"
    print(balance)
else:
    pods = data["myself"]["pods"]
    assert isinstance(pods, list), "invalid pod list"
    ids = [p["id"] for p in pods]
    assert all(isinstance(i, str) and re.fullmatch(r"[A-Za-z0-9_-]+", i) for i in ids), "invalid pod id"
    print(" ".join(ids))
' "$1"
}

cmd_watchdog() {  # stop conservatively if the initial balance cannot be established
  local budget="${1:-15}" max_s="${2:-10800}" start bal0 floor
  start=$(date +%s)
  if ! bal0=$(gql '{ myself { clientBalance } }' | pod_reply balance); then
    echo "cannot establish balance; terminating pods" >&2
    cmd_down
    echo "STOPPED: initial balance unavailable"
    return 0
  fi
  floor=$(python3 -c 'import sys; print(float(sys.argv[1]) - float(sys.argv[2]))' "$bal0" "$budget")
  echo "watchdog: balance $bal0, stops at $floor or after ${max_s}s"
  while true; do
    local s bal ids
    # Check time even while polling fails; network errors cannot bypass the time limit.
    if [ $(( $(date +%s) - start )) -ge "$max_s" ]; then
      cmd_down; echo "STOPPED: time limit"; return 0
    fi
    if s=$(gql '{ myself { clientBalance pods { id } } }') \
        && ids=$(echo "$s" | pod_reply pods) && bal=$(echo "$s" | pod_reply balance); then
      echo "$(date +%H:%M:%S) balance=$bal pods=[$ids]"
      if python3 -c 'import sys; sys.exit(0 if float(sys.argv[1]) <= float(sys.argv[2]) else 1)' "$bal" "$floor"; then
        cmd_down; echo "STOPPED: budget limit"; return 0
      fi
      if [ -z "$ids" ] && [ $(( $(date +%s) - start )) -gt 600 ]; then
        echo "no pods; watchdog exits"; return 0
      fi
    else
      echo "pod polling failed; retrying (time limit still active)" >&2
    fi
    sleep 60
  done
}

cmd_down() {
  local reply ids id
  while true; do
    if reply=$(gql '{ myself { pods { id } } }') && ids=$(echo "$reply" | pod_reply pods); then
      if [ -z "$ids" ]; then
        rm -f "$STATE_DIR/current_pod"
        echo "confirmed no pods"
        return 0
      fi
      for id in $ids; do
        if reply=$(gql "mutation { podTerminate(input: {podId: \"$id\"}) }") \
            && echo "$reply" | pod_reply terminated; then
          echo "terminated $id; awaiting confirmation"
        else
          echo "termination of $id failed; retrying" >&2
        fi
      done
    else
      echo "cannot list pods; retrying shutdown" >&2
    fi
    sleep 5
  done
}

cmd_gpus() {  # GPU types matching $1 (case-insensitive), with secure/community prices
  gql '{ gpuTypes { id displayName memoryInGb securePrice communityPrice secureCloud communityCloud } }' \
    | jget "'\\n'.join(f\"{g['id']} | {g['memoryInGb']} GB | secure {g['securePrice']} | community {g['communityPrice']}\" for g in d['data']['gpuTypes'] if '${1:-}'.lower() in (g['id']+g['displayName']).lower())"
}

cmd_down_one() {  # terminate one pod by id and confirm it is gone
  local id="${1:?pod id}" reply ids
  reply=$(gql "mutation { podTerminate(input: {podId: \"$id\"}) }") && echo "$reply" | pod_reply terminated \
    || die "terminate $id failed"
  for _ in 1 2 3 4 5 6; do
    ids=$(gql '{ myself { pods { id } } }' | pod_reply pods) || { sleep 5; continue; }
    grep -qw "$id" <<< "$ids" || { echo "terminated $id; pods left: [$ids]"; return 0; }
    sleep 5
  done
  die "$id still listed"
}

case "${1:-}" in
  status) cmd_status ;;
  up) cmd_up ;;
  ready) shift; cmd_ready "$@" ;;
  eval) shift; cmd_eval "$@" ;;
  watchdog) shift; cmd_watchdog "$@" ;;
  down) cmd_down ;;
  down-one) shift; cmd_down_one "$@" ;;
  gpus) shift; cmd_gpus "$@" ;;
  *) sed -n '2,14p' "$0"; exit 1 ;;
esac
