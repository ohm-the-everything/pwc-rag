#!/usr/bin/env bash
# Reproduce the load-test runs in the README (macOS host, Ollama installed via Homebrew).
#   c1           50 queries, concurrency 1   -> service time, per-node breakdown
#   c4           100 queries, concurrency 4  -> queueing under load (Ollama: 1 slot)
#   c4-llmgrade  same, with LLM relevance grading (the pre-optimisation RAG grading)
#   c4-par2      same as c4, with Ollama serving 2 requests in parallel
# The API runs natively (embedded Qdrant) to keep the 4 GB Docker VM out of RAM.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH=/opt/homebrew/bin:$PATH
PORT=8000
API_PID=""

start_api() {  # $1 = GRADE_MODE
  GRADE_MODE="$1" uv run uvicorn aiact.api.server:app --port $PORT --log-level warning \
    > loadtest/results/api-"$1".log 2>&1 &
  API_PID=$!
  until curl -sf localhost:$PORT/health > /dev/null; do sleep 2; done
  echo "API up (grade_mode=$1): $(curl -s localhost:$PORT/health)"
}
stop_api() { kill "$API_PID" 2>/dev/null || true; wait "$API_PID" 2>/dev/null || true; }

ollama_parallel() {  # $1 = number of parallel slots
  brew services stop ollama > /dev/null 2>&1 || true
  pkill -f "ollama serve" 2>/dev/null || true
  sleep 2
  OLLAMA_NUM_PARALLEL="$1" OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 \
    nohup ollama serve > loadtest/results/ollama-par"$1".log 2>&1 &
  until curl -sf localhost:11434/api/version > /dev/null; do sleep 1; done
}
restore_ollama() { pkill -f "ollama serve" 2>/dev/null || true; sleep 2; brew services start ollama > /dev/null; }
trap 'stop_api; restore_ollama' EXIT

mkdir -p loadtest/results
ollama_parallel 1

start_api reranker
uv run python -u loadtest/run_load.py --n 50 --concurrency 1 --tag c1
uv run python -u loadtest/run_load.py --n 100 --concurrency 4 --tag c4
stop_api

start_api llm
uv run python -u loadtest/run_load.py --n 100 --concurrency 4 --tag c4-llmgrade
stop_api

ollama_parallel 2
start_api reranker
uv run python -u loadtest/run_load.py --n 100 --concurrency 4 --tag c4-par2
stop_api

uv run python loadtest/analyze.py c1 c4 c4-llmgrade c4-par2
