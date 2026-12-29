#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]] || { echo 'Usage: bash scripts/runtime/verification/verification-worker.sh OUTPUT_ROOT' >&2; exit 2; }
cd "$(dirname "$0")/../../.."
umask 077
# Read the effective API configuration, including Compose overrides.
mode=$(docker compose -f config/compose/compose.yaml exec -T backend python -c 'from dev_agent.engines.qa.next.config import active; print(int(active()))')
if [[ "$mode" == 1 ]]; then
  docker image inspect "${QA_NEXT_BROWSER_IMAGE:-qa-next-browser:local}" "${QA_NEXT_HURL_IMAGE:-qa-next-hurl:local}" >/dev/null
  exec python3 scripts/runtime/qa-next/qa_next_worker.py
fi
[[ "$mode" == 0 ]] || exit 2
root=$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve())' "$1")
mkdir -p "$root"
export DEV_AGENT_COMMAND_CHANNEL=$(python3 -c 'from uuid import uuid4; print(uuid4().hex)')
command=(bash scripts/runtime/shared/backend-command.sh verification)
trap 'timeout 5s "${command[@]}" --stop "$DEV_AGENT_COMMAND_CHANNEL" </dev/null >/dev/null 2>&1 || true' EXIT
trap 'exit 130' INT TERM
"${command[@]}" --start "$DEV_AGENT_COMMAND_CHANNEL"
while true; do
  session=$(timeout 15s "${command[@]}" next --wait </dev/null)
  if [[ -n "$session" ]]; then
    output=$(mktemp -d "$root/$session.XXXXXXXX")
    rmdir "$output"
    bash scripts/runtime/verification/run-queued-verification.sh "$session" "$output" || echo "Verification $session held; inspect stored evidence" >&2
  fi
done
