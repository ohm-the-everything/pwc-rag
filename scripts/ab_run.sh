#!/usr/bin/env bash
# Step 7 A/B (docs/AB_PLAN.md): runs (MODE=free-text|grounded, default free text) interleaved arm by arm, run by run, so pod
# drift hits all arms alike. Usage: scripts/ab_run.sh <pod-id> <first run> <last run> [arms]
#   arms: any of A B C D E (default "A B C D")
# Arm A runs from the ab-before worktree (../pwc-rag-ab-before, its own index); arms B-E
# from this checkout with the index in data/ab-qdrant (data/qdrant may be held by a
# running API). Grounded runs are started separately once the floor arm is chosen.
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
POD="${1:?pod id}" FIRST="${2:?first run}" LAST="${3:?last run}" ARMS="${4:-A B C D}"
export FASTEMBED_CACHE="$ROOT/data/models"
# Several drivers at once (one pod each): give each its own index copies, because an
# embedded Qdrant index can be opened by one process only.
#   IDX=<index for arms B-E> (default data/ab-qdrant), A_IDX=<index for arm A> (default:
#   the worktree's own data/qdrant)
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
    *) echo "unknown arm $1" >&2; exit 1 ;;
  esac
}

for arm in $ARMS; do arm_env "$arm" > /dev/null || exit 1; done  # fail early on a typo

for r in $(seq "$FIRST" "$LAST"); do
  for qs in $SETS; do
    for arm in $ARMS; do
      prefix="ab-$(tr '[:upper:]' '[:lower:]' <<< "$arm")"
      echo "== run $r, $qs, arm $arm ($(date +%H:%M:%S))"
      env $(arm_env "$arm") "$ROOT/scripts/runpod.sh" eval "$POD" "$prefix" "$MODE" "$r" "$r" "${CONCURRENCY:-8}" "$qs"
    done
  done
done
