#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]] || { echo 'Usage: bash scripts/runtime/execution-worker.sh OUTPUT_ROOT' >&2; exit 2; }
cd "$(dirname "$0")/../.."
umask 077
root=$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve())' "$1")
mkdir -p "$root"
while true; do
  run_id=$(timeout 15s docker compose -f infra/compose/compose.yaml exec -T --interactive=false backend python -m dev_agent.features.execution.service next --wait)
  if [[ -n "$run_id" ]]; then
    bash scripts/runtime/run-queued-generation.sh "$run_id" "$root/$run_id" || echo "Run $run_id failed; inspect its stored execution log" >&2
  else
    sleep 3
  fi
done
