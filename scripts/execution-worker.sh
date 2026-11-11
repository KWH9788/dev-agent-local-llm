#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]] || { echo 'Usage: bash scripts/execution-worker.sh OUTPUT_ROOT' >&2; exit 2; }
cd "$(dirname "$0")/.."
umask 077
root=$(realpath -m "$1")
mkdir -p "$root"
while true; do
  run_id=$(timeout 15s docker compose -f infra/compose/compose.yaml exec -T --interactive=false backend python -m dev_agent.execution next)
  if [[ -n "$run_id" ]]; then
    bash scripts/run-queued-generation.sh "$run_id" "$root/$run_id" || echo "Run $run_id failed; inspect its stored execution log" >&2
  else
    sleep 3
  fi
done
