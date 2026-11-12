#!/usr/bin/env bash
set -euo pipefail
[[ $# == 2 && $1 =~ ^[0-9a-fA-F-]{36}$ ]] || { echo 'Usage: bash scripts/run-queued-verification.sh SESSION_UUID NEW_DIRECTORY' >&2; exit 2; }
cd "$(dirname "$0")/.."
umask 077
session=$1
output=$(realpath -m "$2")
[[ ! -e "$output" ]] || exit 2
mkdir "$output"
compose=(docker compose -f infra/compose/compose.yaml)
cli=("${compose[@]}" exec -T --interactive=false backend python -m dev_agent.verification)
# Model loading must not consume the claimed verification/repair lease or attempt.
if ! timeout --kill-after=10s 630s "${cli[@]}" prepare-model "$session" > "$output/model-preparation.json"; then
  timeout 15s "${cli[@]}" hold-queued "$session"
  exit 1
fi
timeout 15s "${cli[@]}" claim "$session" > "$output/claim.json"
read_field() {
  timeout 15s "${compose[@]}" exec -T backend python -c 'import json,sys; print(json.load(sys.stdin).get(sys.argv[1],""))' "$1" < "$output/claim.json"
}
action=$(read_field action)
[[ "$action" != held ]] || exit 1
token=$(read_field token)
finished=0
cleanup() {
  if [[ $finished == 0 ]]; then timeout 15s "${cli[@]}" hold "$session" "$token" >/dev/null || true; fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM
if [[ "$action" == repair ]]; then
  timeout --kill-after=10s 660s "${cli[@]}" repair "$session" "$token" > "$output/repair.json"
else
  timeout --kill-after=10s 660s "${cli[@]}" prepare "$session" "$token" > "$output/manifest.json"
  timeout --kill-after=10s 180s bash scripts/run-verification.sh "$output/manifest.json" "$output/runner" > "$output/observations.json"
  timeout 15s "${compose[@]}" exec -T backend python -m dev_agent.verification finish "$session" "$token" < "$output/observations.json" > "$output/result.json"
fi
finished=1
