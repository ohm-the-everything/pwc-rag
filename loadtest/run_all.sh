#!/usr/bin/env bash
# Reproduce the load-test runs in docs/LOADTEST.md (macOS host, Ollama installed via Homebrew).
#   c1           50 queries, concurrency 1   -> service time, per-node breakdown
#   c4           100 queries, concurrency 4  -> queueing under load (Ollama: 1 slot)
#   c4-llmgrade  same, with LLM relevance grading (the pre-optimisation RAG grading)
#   c4-par2      same as c4, with Ollama serving 2 requests in parallel
# The API runs natively (embedded Qdrant) to keep the 4 GB Docker VM out of RAM.
# Port 8000 must be free: stop any API you started yourself first.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH=/opt/homebrew/bin:$PATH
PORT=8000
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

start_api() {  # $1 = GRADE_MODE
  GRADE_MODE="$1" uv run uvicorn aiact.api.server:app --port $PORT --log-level warning \
    > loadtest/results/api-"$1".log 2>&1 &
  API_PID=$!
  wait_for "localhost:$PORT/health" "$API_PID" "API"
  local health; health=$(curl -s localhost:$PORT/health)
  echo "API up (grade_mode=$1): $health"
  grep -q "\"grade_mode\":\"$1\"" <<< "$health" || { echo "wrong API answered on :$PORT" >&2; exit 1; }
}
stop_api() {
  [[ -n "$API_PID" ]] && { kill "$API_PID" 2>/dev/null || true; wait "$API_PID" 2>/dev/null || true; }
  API_PID=""
}

BREW_OLLAMA_WAS_RUNNING=0
brew services list | grep -qE '^ollama +started' && BREW_OLLAMA_WAS_RUNNING=1

ollama_parallel() {  # $1 = number of parallel slots
  stop_ollama
  brew services stop ollama > /dev/null 2>&1 || true
  sleep 2
  if curl -sf localhost:11434/api/version > /dev/null; then
    echo "another Ollama is still serving :11434; stop it first" >&2; exit 1
  fi
  OLLAMA_NUM_PARALLEL="$1" OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 \
    nohup ollama serve > loadtest/results/ollama-par"$1".log 2>&1 &
  OLLAMA_PID=$!
  wait_for "localhost:11434/api/version" "$OLLAMA_PID" "Ollama"
}
stop_ollama() {
  [[ -n "$OLLAMA_PID" ]] && { kill "$OLLAMA_PID" 2>/dev/null || true; wait "$OLLAMA_PID" 2>/dev/null || true; }
  OLLAMA_PID=""
}
cleanup() {
  stop_api; stop_ollama
  (( BREW_OLLAMA_WAS_RUNNING )) && brew services start ollama > /dev/null || true
}
trap cleanup EXIT

if curl -sf localhost:$PORT/health > /dev/null; then
  echo "something is already serving :$PORT; stop it first" >&2; exit 1
fi
mkdir -p loadtest/results

ollama_parallel 1
start_api reranker
uv run python -u loadtest/run_load.py --n 50 --concurrency 1 --tag c1 --note "ollama slots=1"
uv run python -u loadtest/run_load.py --n 100 --concurrency 4 --tag c4 --note "ollama slots=1"
stop_api

start_api llm
uv run python -u loadtest/run_load.py --n 100 --concurrency 4 --tag c4-llmgrade --note "ollama slots=1"
stop_api

ollama_parallel 2
start_api reranker
uv run python -u loadtest/run_load.py --n 100 --concurrency 4 --tag c4-par2 --note "ollama slots=2"
stop_api

uv run python loadtest/analyze.py c1 c4 c4-llmgrade c4-par2
