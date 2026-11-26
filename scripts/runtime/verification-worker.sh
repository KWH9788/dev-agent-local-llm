#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]] || { echo 'Usage: bash scripts/runtime/verification-worker.sh OUTPUT_ROOT' >&2; exit 2; }
cd "$(dirname "$0")/../.."
umask 077
root=$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve())' "$1")
mkdir -p "$root"
export DEV_AGENT_COMMAND_CHANNEL=$(python3 -c 'from uuid import uuid4; print(uuid4().hex)')
command=(bash scripts/runtime/backend-command.sh verification)
trap 'timeout 5s "${command[@]}" --stop "$DEV_AGENT_COMMAND_CHANNEL" </dev/null >/dev/null 2>&1 || true' EXIT
trap 'exit 130' INT TERM
"${command[@]}" --start "$DEV_AGENT_COMMAND_CHANNEL"
while true; do
  session=$(timeout 15s "${command[@]}" next --wait </dev/null)
  if [[ -n "$session" ]]; then
    output=$(mktemp -d "$root/$session.XXXXXXXX")
    rmdir "$output"
    bash scripts/runtime/run-queued-verification.sh "$session" "$output" || echo "Verification $session held; inspect stored evidence" >&2
  else
    sleep 3
  fi
done
