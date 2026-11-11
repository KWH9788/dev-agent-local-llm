#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]] || { echo 'Usage: bash scripts/verification-worker.sh OUTPUT_ROOT' >&2; exit 2; }
cd "$(dirname "$0")/.."
umask 077
root=$(realpath -m "$1")
mkdir -p "$root"
while true; do
  session=$(timeout 15s docker compose -f infra/compose/compose.yaml exec -T --interactive=false backend python -m dev_agent.verification next)
  if [[ -n "$session" ]]; then
    output=$(mktemp -d "$root/$session.XXXXXXXX")
    rmdir "$output"
    bash scripts/run-queued-verification.sh "$session" "$output" || echo "Verification $session held; inspect stored evidence" >&2
  else
    sleep 3
  fi
done
