#!/usr/bin/env bash
# Parallel-slot sweep (docs/LOADTEST.md section 3): the same seeded workload against
# Ollama with 1-4 decode slots, at 4 concurrent users, plus 1 user at 1 and 2 slots.
#   c1-par1, c1-par2          50 queries, 1 user   -> does a second slot cost a lone user?
#   c4-par1 .. c4-par4        100 queries, 4 users -> throughput and tail per slot count
#
# Runs beside anything already on the machine: its own Ollama on :11435 (OLLAMA_HOST),
# its own API on :8010, and its own index built from data/raw into data/loadtest-qdrant.
# The Homebrew Ollama service and any API on :8000 are left alone; nothing else should
# use the model while this runs, or the timings include that work. Stop Colima/Docker
# first so its VM does not push the machine into swap. About 2.5 hours on the M6 mini.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH=/opt/homebrew/bin:$PATH
export LOADTEST_RESULTS="${LOADTEST_RESULTS:-loadtest/results/sweep}"
API_PORT=8010
OLLAMA_PORT=11435
export QDRANT_PATH="$PWD/data/loadtest-qdrant"
export OLLAMA_BASE_URL="http://127.0.0.1:$OLLAMA_PORT"
API_PID=""
OLLAMA_PID=""
TIMEOUT=300  # seconds to wait for a service to come up

wait_for() {  # $1 = url, $2 = pid that must stay alive, $3 = name
  local t=0
  until curl -sf "$1" > /dev/null; do
    kill -0 "$2" 2>/dev/null || { echo "$3 exited during start-up" >&2; exit 1; }
    (( t++ < TIMEOUT )) || { echo "$3 not ready after ${TIMEOUT}s" >&2; exit 1; }
    sleep 1
  done
}

start_ollama() {  # $1 = number of parallel slots
  stop_ollama
  if curl -sf "127.0.0.1:$OLLAMA_PORT/api/version" > /dev/null; then
    echo "something else is serving :$OLLAMA_PORT; stop it first" >&2; exit 1
  fi
  OLLAMA_HOST="127.0.0.1:$OLLAMA_PORT" OLLAMA_NUM_PARALLEL="$1" OLLAMA_FLASH_ATTENTION=1 \
    OLLAMA_KV_CACHE_TYPE=q8_0 nohup ollama serve > "$LOADTEST_RESULTS/ollama-par$1.log" 2>&1 &
  OLLAMA_PID=$!
  wait_for "127.0.0.1:$OLLAMA_PORT/api/version" "$OLLAMA_PID" "Ollama"
}
stop_ollama() {
  [[ -n "$OLLAMA_PID" ]] && { kill "$OLLAMA_PID" 2>/dev/null || true; wait "$OLLAMA_PID" 2>/dev/null || true; }
  OLLAMA_PID=""
}

start_api() {  # $1 = slots, for the log name; warms the model and the ONNX sessions
  GRADE_MODE=reranker uv run uvicorn aiact.api.server:app --port $API_PORT --log-level warning \
    > "$LOADTEST_RESULTS/api-par$1.log" 2>&1 &
  API_PID=$!
  wait_for "127.0.0.1:$API_PORT/health" "$API_PID" "API"
  local health; health=$(curl -s "127.0.0.1:$API_PORT/health")
  echo "API up (slots=$1): $health"
  grep -q '"llm_status":"ok"' <<< "$health" || { echo "LLM warm-up failed" >&2; exit 1; }
}
stop_api() {
  [[ -n "$API_PID" ]] && { kill "$API_PID" 2>/dev/null || true; wait "$API_PID" 2>/dev/null || true; }
  API_PID=""
}
cleanup() { stop_api; stop_ollama; }
trap cleanup EXIT

if curl -sf "127.0.0.1:$API_PORT/health" > /dev/null; then
  echo "something is already serving :$API_PORT; stop it first" >&2; exit 1
fi
mkdir -p "$LOADTEST_RESULTS"
uv run python -m aiact.ingest.build_index --if-missing

load() {  # $1 = tag, $2 = n, $3 = users, $4 = slots
  uv run python -u loadtest/run_load.py --url "http://127.0.0.1:$API_PORT" --tag "$1" \
    --n "$2" --concurrency "$3" --ollama-slots "$4"
}

for slots in 1 2 3 4; do
  start_ollama "$slots"
  start_api "$slots"
  (( slots <= 2 )) && load "c1-par$slots" 50 1 "$slots"
  load "c4-par$slots" 100 4 "$slots"
  stop_api
done

uv run python loadtest/analyze.py c1-par1 c1-par2 c4-par1 c4-par2 c4-par3 c4-par4
