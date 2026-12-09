#!/bin/bash
# Terminates every RunPod pod of this account when spend since start reaches BUDGET (USD)
# or the wall-clock limit passes. Key from ~/.config/runpod/api_key.
BUDGET=${BUDGET:-15}; FLOOR=${FLOOR:?set FLOOR = starting balance - BUDGET}; MAX_S=${MAX_S:-10800}
K=$(cat ~/.config/runpod/api_key); API=https://api.runpod.io/graphql
q() { curl -s -m 30 -H "Content-Type: application/json" -H "Authorization: Bearer $K" $API -d "$1"; }
start=$(date +%s)
while true; do
  bal=$(q '{"query":"{ myself { clientBalance } }"}' | python3 -c "import json,sys;print(json.load(sys.stdin)['data']['myself']['clientBalance'])" 2>/dev/null)
  ids=$(q '{"query":"{ myself { pods { id } } }"}' | python3 -c "import json,sys;print(' '.join(p['id'] for p in json.load(sys.stdin)['data']['myself']['pods']))" 2>/dev/null)
  echo "$(date +%H:%M:%S) balance=$bal pods=[$ids]"
  over=$(python3 -c "print(1 if '$bal' and float('$bal') <= $FLOOR else 0)" 2>/dev/null)
  if [ "$over" = 1 ] || [ $(( $(date +%s) - start )) -ge $MAX_S ]; then
    for id in $ids; do q "{\"query\":\"mutation { podTerminate(input: {podId: \\\"$id\\\"}) }\"}"; echo " terminated $id"; done
    echo "STOPPED: budget floor or time limit reached"; exit 0
  fi
  [ -z "$ids" ] && [ $(( $(date +%s) - start )) -gt 600 ] && { echo "no pods left; watchdog exits"; exit 0; }
  sleep 60
done
