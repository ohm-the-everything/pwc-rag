#!/usr/bin/env bash
# Step 7/8 A/B (docs/AB_PLAN.md): runs (MODE=free-text|grounded, default free text) interleaved arm by arm, run by run, so pod
# drift hits all arms alike. Usage: scripts/ab_run.sh <pod-id> <first run> <last run> [arms]
#   arms: any of A B C D E F G H I J K P (default "A B C D")
# Step 7 (A-E): A runs from ../pwc-rag-ab-before (its own index); B-E from this checkout
# with data/ab-qdrant (data/qdrant may be held by a running API).
# Step 8 (F-I): F runs the step 7 final code from ../pwc-rag-final (create worktree first:
#   git worktree add ../pwc-rag-final 78facc2); G runs this checkout as is; H runs
#   single-shot baseline mode (EVAL_MODE=baseline); I runs this checkout with
#   EVIDENCE_BUDGET_BY_MODE=true. J runs the routing-fixes branch from ../pwc-rag-fix
#   (guard keeps AI Act role questions; planner also searches the user's question).
# Fixes 3/4/7 (vLLM): P runs main before those fixes (9a4d639 plus the vLLM backend) from
#   ../pwc-rag-pre347 (branch pre347-vllm); G runs this checkout with the fixes.
# Citation fixes: K runs main before them (bf8fe02) from ../pwc-rag-precit.
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
POD="${1:?pod id}" FIRST="${2:?first run}" LAST="${3:?last run}" ARMS="${4:-A B C D}"
export FASTEMBED_CACHE="$ROOT/data/models"
# Several drivers at once (one pod each): give each its own index copies, because an
# embedded Qdrant index can be opened by one process only.
#   IDX=<index for arms B-E, G-I> (default data/ab-qdrant), A_IDX=<index for arm A>
#   (default: the worktree's own data/qdrant), F_IDX=<index for arm F> (default: $IDX)
IDX="${IDX:-$ROOT/data/ab-qdrant}"
SETS="${SETS:-eval/questions.yaml eval/heldout.yaml eval/external.yaml}"
MODE="${MODE:-free-text}"  # free-text or grounded

arm_env() {  # prints the env assignments for an arm
  case "$1" in
    A) echo "EVAL_ROOT=$ROOT/../pwc-rag-ab-before${A_IDX:+ QDRANT_PATH=$A_IDX}" ;;
    B) echo "QDRANT_PATH=$IDX" ;;
    C) echo "QDRANT_PATH=$IDX RERANK_FLOOR=-2" ;;
    D) echo "QDRANT_PATH=$IDX RERANK_FLOOR=-10" ;;
    E) echo "QDRANT_PATH=$IDX RERANK_FLOOR=-10 RERANK_MODEL=Xenova/ms-marco-MiniLM-L-12-v2" ;;
    F) echo "EVAL_ROOT=$ROOT/../pwc-rag-final QDRANT_PATH=${F_IDX:-$IDX}" ;;
    G) echo "QDRANT_PATH=$IDX" ;;
    H) echo "QDRANT_PATH=$IDX EVAL_MODE=baseline" ;;
    I) echo "QDRANT_PATH=$IDX EVIDENCE_BUDGET_BY_MODE=true" ;;
    J) echo "EVAL_ROOT=$ROOT/../pwc-rag-fix QDRANT_PATH=$IDX" ;;
    P) echo "EVAL_ROOT=$ROOT/../pwc-rag-pre347 QDRANT_PATH=$IDX" ;;
    K) echo "EVAL_ROOT=$ROOT/../pwc-rag-precit QDRANT_PATH=$IDX" ;;
    *) echo "unknown arm $1" >&2; exit 1 ;;
  esac
}

for arm in $ARMS; do arm_env "$arm" > /dev/null || exit 1; done  # fail early on a typo

for r in $(seq "$FIRST" "$LAST"); do
  for qs in $SETS; do
    for arm in $ARMS; do
      prefix="${PREFIX:-ab}-$(tr '[:upper:]' '[:lower:]' <<< "$arm")"
      echo "== run $r, $qs, arm $arm ($(date +%H:%M:%S))"
      env $(arm_env "$arm") "$ROOT/scripts/runpod.sh" eval "$POD" "$prefix" "$MODE" "$r" "$r" "${CONCURRENCY:-8}" "$qs"
    done
  done
done
