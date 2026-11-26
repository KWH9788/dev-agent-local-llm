#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]] || { echo 'Usage: bash scripts/runtime/verification-worker.sh OUTPUT_ROOT' >&2; exit 2; }
cd "$(dirname "$0")/../.."
umask 077
root=$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve())' "$1")
mkdir -p "$root"
while true; do
  session=$(timeout 15s docker compose -f infra/compose/compose.yaml exec -T --interactive=false backend python -m dev_agent.features.verification.service next --wait)
  if [[ -n "$session" ]]; then
    output=$(mktemp -d "$root/$session.XXXXXXXX")
    rmdir "$output"
    bash scripts/runtime/run-queued-verification.sh "$session" "$output" || echo "Verification $session held; inspect stored evidence" >&2
  else
    sleep 3
  fi
done
