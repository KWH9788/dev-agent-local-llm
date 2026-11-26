#!/usr/bin/env bash
# A trusted operator runs this on the Docker host. Generated code never gets Docker access.
set -euo pipefail
[[ $# == 2 && $1 =~ ^[0-9a-fA-F-]{36}$ ]] || { echo 'Usage: bash scripts/runtime/run-queued-generation.sh RUN_UUID NEW_OUTPUT_DIRECTORY' >&2; exit 2; }
cd "$(dirname "$0")/../.."
umask 077
run_id=$1
output=$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve())' "$2")
[[ ! -e "$output" ]] || { echo 'Output directory must be new' >&2; exit 2; }
mkdir "$output"
compose=(docker compose -f infra/compose/compose.yaml)
if ! timeout 15s "${compose[@]}" exec -T --interactive=false backend python -m dev_agent.features.execution.service claim "$run_id" > "$output/generation.json"; then
  rm "$output/generation.json"
  rmdir "$output"
  exit 1
fi
token=$(timeout 15s "${compose[@]}" exec -T backend python -c 'import json,sys; from uuid import UUID; print(UUID(json.load(sys.stdin)["execution"]["token"]))' < "$output/generation.json")
runner_pid=
stage=preparing
finished=0
logfile="$output/worker.log"
: > "$logfile"
cleanup() {
  local code=$?
  trap - EXIT INT TERM
  if [[ -n "$runner_pid" ]]; then
    kill -TERM "$runner_pid" 2>/dev/null || true
    wait "$runner_pid" 2>/dev/null || true
  fi
  if [[ $finished == 0 ]]; then
    timeout 15s "${compose[@]}" exec -T backend python -m dev_agent.features.execution.service finish "$run_id" "$token" "$stage" 125 < "$logfile" >/dev/null || true
  fi
  exit "$code"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
timeout --kill-after=10s 240s bash scripts/runtime/run-generated.sh "$output/generation.json" "$output/result" > "$logfile" 2>&1 &
runner_pid=$!
while kill -0 "$runner_pid" 2>/dev/null; do
  if [[ -f "$output/result/stage.txt" ]]; then stage=$(cat "$output/result/stage.txt"); fi
  logsource=$logfile
  if [[ -s "$output/result/test.log" ]]; then logsource="$output/result/test.log"; fi
  head -c 1048576 "$logsource" | timeout 15s "${compose[@]}" exec -T backend python -m dev_agent.features.execution.service progress "$run_id" "$token" "$stage" >/dev/null
  sleep 2
done
result=0
wait "$runner_pid" || result=$?
runner_pid=
if [[ -f "$output/result/stage.txt" ]]; then stage=$(cat "$output/result/stage.txt"); fi
head -c 1048576 "$logfile" | timeout 15s "${compose[@]}" exec -T backend python -m dev_agent.features.execution.service finish "$run_id" "$token" "$stage" "$result" > "$output/execution.json"
finished=1
cat "$logfile"
exit "$result"
