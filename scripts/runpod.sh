#!/bin/bash
# RunPod control for GPU eval runs. Every step that went wrong by hand is scripted here.
#
#   scripts/runpod.sh status                 balance, spend rate, pods
#   scripts/runpod.sh up                     deploy an Ollama, vLLM or Strata pod (BACKEND=ollama|vllm|strata), print its URL
#   scripts/runpod.sh ready <pod-id>         wait for server, verify model, run warm-up check
#   scripts/runpod.sh eval <pod-id> <prefix> <grounded|free-text> <first> <last> [concurrency] [questions.yaml]
#     Arms are environment variables read by the eval, e.g. RERANK_FLOOR=-2 (see docs/AB_PLAN.md);
#     EVAL_ROOT=<checkout> runs that checkout's eval/run_eval.py (results land in its eval/results);
#     the run's settings are recorded in each result's meta.
#                                            repeated eval runs; checks each run used the mode
#   scripts/runpod.sh watchdog [budget-usd] [max-seconds]
#                                            terminate all pods at the budget or time limit
#   scripts/runpod.sh logs <pod-id> [lines]  recent system and container logs (default 100)
#   scripts/runpod.sh info <pod-id>          status, container uptime, GPU memory (is it loading or crashing?)
#   scripts/runpod.sh down                   terminate every pod of the account
#   scripts/runpod.sh down-one <pod-id>      terminate one pod
#   scripts/runpod.sh gpus [filter]          GPU types and prices (e.g. gpus h200)
# BACKEND=strata serves a large model with the Strata engine (github.com/Niko1221/Strata, Docker image
# ghcr.io/niko1221/strata): STRATA_FAMILY/STRATA_MODEL (default qwen / IQ3_XXS = Qwen3.8-Flash-Next),
# STRATA_PARALLEL slots (default 8), STRATA_CONTEXT (default 32k). The first start downloads the model
# (~70 GB) into a pod volume. Clients need a key: it is made once in $STATE_DIR/strata_api_key (chmod 600)
# and passed to the pod and to the eval through the environment, never on a command line.
# OLLAMA_PARALLEL=<n> (default 8) sets the pod's parallel slots; the pod's context is 8k,
# the size the evals request (a larger default context with many slots can push the
# model off the GPU).
#
# Key: ~/.config/runpod/api_key (chmod 600, outside the repo). GraphQL for control, REST v2 for logs.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KEY_FILE="${RUNPOD_KEY_FILE:-$HOME/.config/runpod/api_key}"
API=https://api.runpod.io/graphql
BACKEND="${BACKEND:-ollama}"
VLLM_IMAGE="${VLLM_IMAGE:-vllm/vllm-openai:v0.35.0}"
# The pinned image ships CUDA 13.2.1. An explicit empty value disables host filtering.
VLLM_CUDA_VERSIONS="${VLLM_CUDA_VERSIONS-13.2,13.3,13.4,13.5}"
VLLM_DTYPE="${VLLM_DTYPE:-bf16}"
VLLM_MAX_NUM_SEQS="${VLLM_MAX_NUM_SEQS:-64}"
VLLM_GPU_MEM_UTIL="${VLLM_GPU_MEM_UTIL:-0.90}"
VLLM_STRUCTURED_BACKEND="${VLLM_STRUCTURED_BACKEND:-auto}"
VLLM_GPUS="${VLLM_GPUS:-SECURE:NVIDIA H100 PCIe,SECURE:NVIDIA H100 NVL,SECURE:NVIDIA RTX PRO 6000 Blackwell Server Edition,SECURE:NVIDIA L40S,SECURE:NVIDIA H200}"
STATE_DIR="${STATE_DIR:-$HOME/.config/runpod}"
STRATA_IMAGE="${STRATA_IMAGE:-ghcr.io/niko1221/strata:0.2.33-cuda13}"
STRATA_FAMILY="${STRATA_FAMILY:-qwen}"
STRATA_MODEL="${STRATA_MODEL:-IQ3_XXS}"
STRATA_PARALLEL="${STRATA_PARALLEL:-8}"
STRATA_CONTEXT="${STRATA_CONTEXT:-32k}"
STRATA_VOLUME_GB="${STRATA_VOLUME_GB:-150}"
STRATA_KEY_FILE="$STATE_DIR/strata_api_key"
# The engine is built for RTX-class cards (RTX 20-50, RTX PRO); the model needs ~47 GB of RAM + VRAM.
STRATA_GPUS="${STRATA_GPUS:-SECURE:NVIDIA RTX PRO 6000 Blackwell Server Edition,SECURE:NVIDIA RTX PRO 6000 Blackwell Workstation Edition,COMMUNITY:NVIDIA RTX PRO 6000 Blackwell Server Edition}"
UA="eval-client/1.0"  # the pod proxy (Cloudflare) rejects Python's default user agent

die() { echo "error: $*" >&2; exit 1; }
validate_pod_id() { [[ "${1-}" =~ ^[A-Za-z0-9_-]+$ ]] || die "invalid pod id: ${1-}"; }
validate_strata_value() { [[ "${2-}" =~ ^[A-Za-z0-9._:/-]+$ ]] || die "invalid $1: ${2-}"; }
[[ "$BACKEND" == ollama || "$BACKEND" == vllm || "$BACKEND" == strata ]] || die "BACKEND must be ollama, vllm or strata (got $BACKEND)"
if [ "$BACKEND" = "strata" ]; then
  MODEL="${MODEL:-$STRATA_FAMILY/$STRATA_MODEL}"
  GPUS="${GPUS:-$STRATA_GPUS}"
elif [ "$BACKEND" = "vllm" ]; then
  MODEL="${MODEL:-${VLLM_MODEL:-Qwen/Qwen3.5-9B}}"
  GPUS="${GPUS:-$VLLM_GPUS}"
else
  MODEL="${MODEL:-qwen3.5:9b}"
  # cheapest suitable first; the model needs ~7 GB VRAM, 8 parallel slots fit in 24 GB
  # secure cloud first: a community 4090 once ran the model on CPU (size_vram 0)
  GPUS="${GPUS:-SECURE:NVIDIA GeForce RTX 4090,SECURE:NVIDIA RTX A6000,SECURE:NVIDIA L40S,COMMUNITY:NVIDIA GeForce RTX 4090,SECURE:NVIDIA GeForce RTX 3090}"
fi
[ -r "$KEY_FILE" ] || die "no API key at $KEY_FILE (save it with: pbpaste | tr -d '[:space:]' > $KEY_FILE; chmod 600 $KEY_FILE)"

auth_header() { printf 'Authorization: Bearer %s\n' "$(<"$KEY_FILE")"; }

gql() (  # gql '<graphql>' -> JSON; the bearer header travels over stdin, the body through a private
  # temp file (a pod's env can hold a key, which must not show in the process list)
  body=$(umask 077; mktemp) || exit
  trap 'rm -f "$body"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  printf '%s' "$1" | python3 -c 'import json,sys; print(json.dumps({"query": sys.stdin.read()}))' > "$body" || exit
  auth_header | \
    curl -sS --fail-with-body -m 60 -H "Content-Type: application/json" -H @- "$API" -d @"$body"
)
jget() { python3 -c "import json,sys; d=json.load(sys.stdin); print(eval(sys.argv[1]))" "$1"; }
url() {
  if [ "$BACKEND" = "strata" ]; then
    echo "https://$1-8080.proxy.runpod.net"
  elif [ "$BACKEND" = "vllm" ]; then
    echo "https://$1-8000.proxy.runpod.net"
  else
    echo "https://$1-11434.proxy.runpod.net"
  fi
}

cmd_status() {
  gql '{ myself { clientBalance currentSpendPerHr pods { id name desiredStatus costPerHr machine { gpuDisplayName } } } }' \
    | jget '"balance=%.2f spend/h=%.2f pods=%s" % (d["data"]["myself"]["clientBalance"], d["data"]["myself"]["currentSpendPerHr"], [(p["id"], p["machine"]["gpuDisplayName"] if p.get("machine") else None, p["costPerHr"], p["desiredStatus"]) for p in d["data"]["myself"]["pods"]])'
}

cmd_up() {
  local docker_args="" vllm_dtype="" cuda_filter="" compat_env="" strata_env=""
  if [ "$BACKEND" = "strata" ]; then
    validate_strata_value STRATA_IMAGE "$STRATA_IMAGE"
    validate_strata_value STRATA_FAMILY "$STRATA_FAMILY"
    validate_strata_value STRATA_MODEL "$STRATA_MODEL"
    validate_strata_value STRATA_PARALLEL "$STRATA_PARALLEL"
    validate_strata_value STRATA_CONTEXT "$STRATA_CONTEXT"
    strata_key  # make the key before the pod needs it
    cuda_filter=$(python3 -c '
import json, sys
versions = [v.strip() for v in sys.argv[1].split(",") if v.strip()]
if versions:
    print("allowedCudaVersions: " + json.dumps(versions) + ",")
' "$VLLM_CUDA_VERSIONS")
    # GraphQL input literal; the key is read from the file, never from an argument
    strata_env=$(python3 -c '
import json, sys
from pathlib import Path
key = Path(sys.argv[1]).read_text().strip()
env = {"FAMILY": sys.argv[2], "MODEL": sys.argv[3], "PARALLEL": sys.argv[4], "CONTEXT": sys.argv[5],
       "VISION": "off", "TUNE": "skip", "API_KEY": key}
print("[" + ",".join("{key:%s,value:%s}" % (json.dumps(k), json.dumps(v)) for k, v in env.items()) + "]")
' "$STRATA_KEY_FILE" "$STRATA_FAMILY" "$STRATA_MODEL" "$STRATA_PARALLEL" "$STRATA_CONTEXT")
  elif [ "$BACKEND" = "vllm" ]; then
    case "$VLLM_DTYPE" in
      bf16) vllm_dtype=bfloat16 ;;
      fp8*) vllm_dtype=auto ;;
      *) vllm_dtype="$VLLM_DTYPE" ;;
    esac
    cuda_filter=$(python3 -c '
import json, sys
versions = [v.strip() for v in sys.argv[1].split(",") if v.strip()]
if versions:
    print("allowedCudaVersions: " + json.dumps(versions) + ",")
' "$VLLM_CUDA_VERSIONS")
    if [[ "${VLLM_ENABLE_CUDA_COMPATIBILITY:-0}" == 1 ]]; then
      compat_env=',{key:"VLLM_ENABLE_CUDA_COMPATIBILITY",value:"1"}'
    fi
    docker_args=$(python3 -c '
import json, sys
model, dtype, mem, seqs, sb = sys.argv[1:]
args = (
    f"--model {model} --host 0.0.0.0 --port 8000 --dtype {dtype} "
    f"--max-model-len 8192 --language-model-only --enable-prefix-caching "
    f"--gpu-memory-utilization {mem} --max-num-seqs {seqs} "
    # RunPod strips JSON quotes when it splits dockerArgs. Use the dotted CLI option.
    f"--structured-outputs-config.backend {sb}"
)
print(json.dumps(args))
' "$MODEL" "$vllm_dtype" "$VLLM_GPU_MEM_UTIL" "$VLLM_MAX_NUM_SEQS" "$VLLM_STRUCTURED_BACKEND")
  fi
  local IFS=','
  for spec in $GPUS; do
    local cloud="${spec%%:*}" gpu="${spec#*:}"
    local r
    if [ "$BACKEND" = "strata" ]; then
      r=$(gql "mutation { podFindAndDeployOnDemand(input: { cloudType: $cloud, gpuCount: 1, gpuTypeId: \"$gpu\", name: \"aiact-eval-strata\", imageName: \"$STRATA_IMAGE\", containerDiskInGb: 30, volumeInGb: $STRATA_VOLUME_GB, volumeMountPath: \"/data\", $cuda_filter ports: \"8080/http\", env: $strata_env }) { id costPerHr machine { gpuDisplayName } } }")
    elif [ "$BACKEND" = "vllm" ]; then
      r=$(gql "mutation { podFindAndDeployOnDemand(input: { cloudType: $cloud, gpuCount: 1, gpuTypeId: \"$gpu\", name: \"aiact-eval-vllm\", imageName: \"$VLLM_IMAGE\", containerDiskInGb: 50, volumeInGb: 0, $cuda_filter ports: \"8000/http\", dockerArgs: $docker_args, env: [{key:\"HF_HUB_ENABLE_HF_TRANSFER\",value:\"1\"}$compat_env] }) { id costPerHr machine { gpuDisplayName } } }")
    else
      r=$(gql "mutation { podFindAndDeployOnDemand(input: { cloudType: $cloud, gpuCount: 1, gpuTypeId: \"$gpu\", name: \"aiact-eval-ollama\", imageName: \"ollama/ollama:latest\", containerDiskInGb: 30, volumeInGb: 0, ports: \"11434/http\", env: [{key:\"OLLAMA_HOST\",value:\"0.0.0.0\"},{key:\"OLLAMA_NUM_PARALLEL\",value:\"${OLLAMA_PARALLEL:-8}\"},{key:\"OLLAMA_KEEP_ALIVE\",value:\"60m\"},{key:\"OLLAMA_CONTEXT_LENGTH\",value:\"8192\"}] }) { id costPerHr machine { gpuDisplayName } } }")
    fi
    if echo "$r" | grep -q '"id"'; then
      local id; id=$(echo "$r" | jget 'd["data"]["podFindAndDeployOnDemand"]["id"]')
      echo "$r" | jget '"deployed %s on %s at $%s/h" % (d["data"]["podFindAndDeployOnDemand"]["id"], d["data"]["podFindAndDeployOnDemand"]["machine"]["gpuDisplayName"], d["data"]["podFindAndDeployOnDemand"]["costPerHr"])'
      echo "$id" > "$STATE_DIR/current_pod"
      if [ "$BACKEND" = "strata" ]; then
        validate_pod_id "$id"
        printf '%s\n' \
          "STRATA_IMAGE=$STRATA_IMAGE" \
          "STRATA_FAMILY=$STRATA_FAMILY" \
          "STRATA_MODEL=$STRATA_MODEL" \
          "STRATA_PARALLEL=$STRATA_PARALLEL" \
          "STRATA_CONTEXT=$STRATA_CONTEXT" \
          > "$STATE_DIR/strata_deploy_$id"
      fi
      echo "url: $(url "$id")"
      echo "next: scripts/runpod.sh watchdog (in the background), then scripts/runpod.sh ready $id"
      return 0
    fi
    echo "  $cloud $gpu: $(echo "$r" | jget 'd.get("errors",[{}])[0].get("message","?")' 2>/dev/null || echo "$r")" >&2
  done
  if [ -n "$cuda_filter" ]; then
    die "no GPU available from the list with VLLM_CUDA_VERSIONS=$VLLM_CUDA_VERSIONS (set VLLM_CUDA_VERSIONS='' to disable the filter)"
  fi
  die "no GPU available from the list; try later or set GPUS"
}

cmd_logs() (
  local id="${1-}" lines="${2-100}" errors output rc=0
  [[ "$id" =~ ^[A-Za-z0-9_-]+$ && "$lines" =~ ^[1-9][0-9]*$ ]] || die "invalid pod id or line count"
  # REST v2 returns an open-ended event stream. Bound the snapshot even on a quiet pod.
  # Keep curl diagnostics separate so only the expected timeout (28) stays quiet.
  errors=$(mktemp)
  trap 'rm -f "$errors"' EXIT
  output=$(auth_header | \
    curl -sSfN -m 5 -H @- "https://api.runpod.io/v2/pods/$id/logs?tail=$lines" 2>"$errors" | \
    python3 -c '
import collections, json, sys
rows = collections.deque(maxlen=int(sys.argv[1]))
sys.stdin.reconfigure(encoding="utf-8", errors="replace")
for event in sys.stdin:
    if not event.startswith("data:") or not event.endswith("\n"):
        continue
    try:
        row = json.loads(event[5:])
    except json.JSONDecodeError:
        continue
    if isinstance(row, dict) and all(key in row for key in ("ts", "source", "line")):
        rows.append(row)
for row in rows:
    print(row["ts"], row["source"], row["line"])
' "$lines") || rc=$?
  if [ -n "$output" ]; then
    printf '%s\n' "$output"
  fi
  if [ "$rc" != 0 ] && [ "$rc" != 28 ]; then
    cat "$errors" >&2
    return "$rc"
  fi
  [ -n "$output" ] || die "no pod logs received"
)

pod_info() {  # one line: status, container uptime, GPU memory/use; an uptime that resets = crash loop
  gql "{ pod(input: {podId: \"$1\"}) { desiredStatus lastStatusChange runtime { uptimeInSeconds gpus { gpuUtilPercent memoryUtilPercent } container { cpuPercent memoryPercent } } } }" \
    | python3 -c "$(cat <<'PY_INFO'
import json, sys
p = json.load(sys.stdin)["data"]["pod"] or {}
rt = p.get("runtime") or {}
g = (rt.get("gpus") or [{}])[0] or {}
c = rt.get("container") or {}
print("status=%s uptime=%ss gpu_mem=%s%% gpu_util=%s%% cpu=%s%% ram=%s%% (%s)" % (
    p.get("desiredStatus"), rt.get("uptimeInSeconds"), g.get("memoryUtilPercent"),
    g.get("gpuUtilPercent"), c.get("cpuPercent"), c.get("memoryPercent"), p.get("lastStatusChange")))
PY_INFO
)" || echo "pod info unavailable"
}

cmd_ready_vllm() {
  local id="$1" u="$2" minutes="${VLLM_READY_MIN:-25}" t0; t0=$(date +%s)
  while [ $(( $(date +%s) - t0 )) -lt $(( minutes * 60 )) ]; do
    curl -sf -m 10 -A "$UA" "$u/health" >/dev/null && break
    echo "$(date +%H:%M:%S) not ready: $(pod_info "$id")"
    sleep 60
  done
  curl -sf -m 10 -A "$UA" "$u/health" >/dev/null || die "vLLM not up after $minutes min"
  echo "health ok after $(( $(date +%s) - t0 ))s"
  echo "vllm $(curl -sf -m 10 -A "$UA" "$u/version")"
  curl -sf -m 10 -A "$UA" "$u/v1/models" | python3 -c '
import json, sys
d = json.load(sys.stdin)
ids = [m["id"] for m in d.get("data", [])]
assert sys.argv[1] in ids, f"{sys.argv[1]} not in {ids}"
' "$MODEL" || die "model $MODEL not served by $u/v1/models"
  local warmup_req
  warmup_req=$(python3 -c 'import json,sys; print(json.dumps({
    "model": sys.argv[1],
    "messages": [{"role": "user", "content": "Is the EU AI Act about AI?"}],
    "temperature": 0.0,
    "max_tokens": 32,
    "chat_template_kwargs": {"enable_thinking": False},
    "response_format": {"type": "json_schema", "json_schema": {
      "name": "GuardDecision",
      "schema": {"type": "object", "properties": {"in_scope": {"type": "boolean"}}, "required": ["in_scope"]}
    }}
  }))' "$MODEL")
  curl -sf -m 120 -A "$UA" -H "Content-Type: application/json" \
    "$u/v1/chat/completions" -d "$warmup_req" | python3 -c '
import json, sys
d = json.load(sys.stdin)
content = d["choices"][0]["message"]["content"]
assert "<think>" not in content, f"thinking leaked: {content!r}"
parsed = json.loads(content)
assert isinstance(parsed, dict) and isinstance(parsed.get("in_scope"), bool), f"unexpected JSON: {parsed!r}"
' || die "vLLM warm-up failed"
  echo "ready: $u ($MODEL)"
}

strata_key() {  # make the pod's API key once; it never goes on a command line
  if [ ! -s "$STRATA_KEY_FILE" ]; then
    (umask 077; openssl rand -hex 24 > "$STRATA_KEY_FILE")
  fi
  chmod 600 "$STRATA_KEY_FILE"
}
strata_auth() { printf 'Authorization: Bearer %s\n' "$(<"$STRATA_KEY_FILE")"; }

cmd_ready_strata() {
  local id="$1" u="$2" minutes="${STRATA_READY_MIN:-45}" t0 served; t0=$(date +%s)
  rm -f "$STATE_DIR/strata_model_$id"
  [ -r "$STRATA_KEY_FILE" ] && [ -s "$STRATA_KEY_FILE" ] \
    || die "missing or empty Strata API key at $STRATA_KEY_FILE (deploy with 'BACKEND=strata scripts/runpod.sh up' first)"
  # /health answers without a key; /v1/models needs it and lists the model once it is loaded
  while [ $(( $(date +%s) - t0 )) -lt $(( minutes * 60 )) ]; do
    served=$(strata_auth | curl -sf -m 10 -A "$UA" -H @- "$u/v1/models" 2>/dev/null \
      | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["data"][0]["id"])' 2>/dev/null) && [ -n "$served" ] && break
    echo "$(date +%H:%M:%S) not ready: $(pod_info "$id")"
    sleep 60
  done
  [ -n "${served:-}" ] || die "Strata not serving after $minutes min (scripts/runpod.sh logs $id)"
  echo "serving after $(( $(date +%s) - t0 ))s: $served"
  local warmup_req
  warmup_req=$(python3 -c 'import json,sys; print(json.dumps({
    "model": sys.argv[1],
    "messages": [{"role": "user", "content": "Is the EU AI Act about AI?"}],
    "temperature": 0.0,
    "max_tokens": 64,
    "chat_template_kwargs": {"enable_thinking": False},
    "response_format": {"type": "json_schema", "json_schema": {
      "name": "GuardDecision",
      "schema": {"type": "object", "properties": {"in_scope": {"type": "boolean"}}, "required": ["in_scope"]}
    }}
  }))' "$served")
  strata_auth | curl -sf -m 300 -A "$UA" -H @- -H "Content-Type: application/json" \
    "$u/v1/chat/completions" -d "$warmup_req" | python3 -c '
import json, sys
d = json.load(sys.stdin)
content = d["choices"][0]["message"]["content"]
assert "<think>" not in content, f"thinking leaked: {content!r}"
parsed = json.loads(content)
assert isinstance(parsed, dict) and isinstance(parsed.get("in_scope"), bool), f"unexpected JSON: {parsed!r}"
print("warm-up ok:", content, d.get("usage"))
' || die "Strata warm-up failed"
  echo "$served" > "$STATE_DIR/strata_model_$id"
  echo "ready: $u ($served)"
}

cmd_ready() {
  local id="${1-}" u
  validate_pod_id "$id"
  u=$(url "$id")
  if [ "$BACKEND" = "strata" ]; then
    cmd_ready_strata "$id" "$u"
    return
  fi
  if [ "$BACKEND" = "vllm" ]; then
    cmd_ready_vllm "$id" "$u"
    return
  fi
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
  local id="${1-}"
  validate_pod_id "$id"
  local prefix="${2:?tag prefix}" mode="${3:?grounded|free-text}"
  local first="${4:?first run}" last="${5:?last run}"
  local default_conc=8
  [ "$BACKEND" = "vllm" ] && default_conc=32
  local deploy_image="" deploy_family="" deploy_model="" deploy_parallel="" deploy_context=""
  if [ "$BACKEND" = "strata" ]; then
    local deploy_file="$STATE_DIR/strata_deploy_$id" line key val
    [ -r "$deploy_file" ] && [ -s "$deploy_file" ] \
      || die "missing deploy metadata $deploy_file (deploy with 'BACKEND=strata scripts/runpod.sh up' first)"
    while IFS= read -r line || [ -n "$line" ]; do
      [ -z "$line" ] && continue
      [[ "$line" == *=* ]] || die "invalid line in $deploy_file: $line"
      key="${line%%=*}"
      val="${line#*=}"
      validate_strata_value "$key" "$val"
      case "$key" in
        STRATA_IMAGE) deploy_image="$val" ;;
        STRATA_FAMILY) deploy_family="$val" ;;
        STRATA_MODEL) deploy_model="$val" ;;
        STRATA_PARALLEL) deploy_parallel="$val" ;;
        STRATA_CONTEXT) deploy_context="$val" ;;
        *) die "unknown key in $deploy_file: $key" ;;
      esac
    done < "$deploy_file"
    [ -n "$deploy_image" ] && [ -n "$deploy_family" ] && [ -n "$deploy_model" ] \
      && [ -n "$deploy_parallel" ] && [ -n "$deploy_context" ] \
      || die "incomplete deploy metadata in $deploy_file"
    default_conc="$deploy_parallel"
  fi
  local conc="${6:-$default_conc}" questions="${7:-eval/questions.yaml}"
  [[ "$mode" == grounded || "$mode" == free-text ]] || die "mode must be grounded or free-text"
  local eval_mode="${EVAL_MODE:-agent}"
  [[ "$eval_mode" == agent || "$eval_mode" == baseline ]] || die "EVAL_MODE must be agent or baseline"
  local gpu
  gpu=$(gql '{ myself { pods { id machine { gpuDisplayName } } } }' \
        | jget "next((p['machine']['gpuDisplayName'] for p in d['data']['myself']['pods'] if p['id']=='$id'), '?')")
  # EVAL_ROOT: run another checkout's eval (A/B "before" worktree) with this wrapper
  cd "${EVAL_ROOT:-$ROOT}"
  if [ "$BACKEND" = "strata" ]; then
    [ -s "$STATE_DIR/strata_model_$id" ] || die "run 'ready $id' first (it records the served model)"
    [ -r "$STRATA_KEY_FILE" ] && [ -s "$STRATA_KEY_FILE" ] \
      || die "missing or empty Strata API key at $STRATA_KEY_FILE"
    export LLM_BACKEND=openai
    export OPENAI_BASE_URL="$(url "$id")/v1"
    export OPENAI_MODEL; OPENAI_MODEL=$(<"$STATE_DIR/strata_model_$id")
    export OPENAI_API_KEY; OPENAI_API_KEY=$(<"$STRATA_KEY_FILE")
    export EVAL_ENGINE=strata
    export EVAL_PRECISION="$deploy_model"
    export EVAL_HARDWARE="RunPod $gpu, Strata ${deploy_image##*:}, $OPENAI_MODEL ($deploy_family $deploy_model)"
  elif [ "$BACKEND" = "vllm" ]; then
    export LLM_BACKEND=openai
    export OPENAI_BASE_URL="$(url "$id")/v1"
    export OPENAI_MODEL="$MODEL"
    export EVAL_ENGINE=vllm
    export EVAL_PRECISION="${VLLM_DTYPE:-bf16}"
    export EVAL_HARDWARE="RunPod $gpu, vLLM, $MODEL ${VLLM_DTYPE:-bf16}"
  else
    export OLLAMA_BASE_URL; OLLAMA_BASE_URL=$(url "$id")
    export EVAL_HARDWARE="RunPod $gpu, Ollama, $MODEL GGUF"
  fi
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
  logs) shift; cmd_logs "$@" ;;
  status) cmd_status ;;
  up) cmd_up ;;
  ready) shift; cmd_ready "$@" ;;
  eval) shift; cmd_eval "$@" ;;
  watchdog) shift; cmd_watchdog "$@" ;;
  info) shift; pod_info "${1:?pod id}" ;;
  down) cmd_down ;;
  down-one) shift; cmd_down_one "$@" ;;
  gpus) shift; cmd_gpus "$@" ;;
  *) sed -n '2,18p' "$0"; exit 1 ;;
esac
