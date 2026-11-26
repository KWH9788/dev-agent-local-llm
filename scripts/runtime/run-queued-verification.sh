#!/usr/bin/env bash
set -euo pipefail
[[ $# == 2 && $1 =~ ^[0-9a-fA-F-]{36}$ ]] || { echo 'Usage: bash scripts/runtime/run-queued-verification.sh SESSION_UUID NEW_DIRECTORY' >&2; exit 2; }
cd "$(dirname "$0")/../.."
umask 077
session=$1
output=$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve())' "$2")
[[ ! -e "$output" ]] || exit 2
mkdir "$output"
compose=(docker compose -f infra/compose/compose.yaml)
cli=("${compose[@]}" exec -T --interactive=false backend python -m dev_agent.features.verification.service)
# Model loading must not consume the claimed verification/repair lease or attempt.
if ! timeout --kill-after=10s 630s "${cli[@]}" prepare-model "$session" > "$output/model-preparation.json"; then
  timeout 15s "${cli[@]}" hold-queued "$session"
  exit 1
fi
timeout 15s "${cli[@]}" claim "$session" > "$output/claim.json"
# Claim metadata is trusted JSON, not executable customer code.
read -r action token < <(python3 - "$output/claim.json" <<'PYCLAIM'
import json,sys
from uuid import UUID
with open(sys.argv[1]) as source:
    row=json.load(source)
action=row['action']
if action not in ('verify','repair','held'): raise ValueError('Unknown claim action')
print(action, str(UUID(row['token'])) if action!='held' else '-')
PYCLAIM
)
[[ "$action" != held ]] || exit 1
finished=0
cleanup() {
  if [[ $finished == 0 ]]; then timeout 15s "${cli[@]}" hold "$session" "$token" >/dev/null || true; fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM
if [[ "$action" == repair ]]; then
  timeout --kill-after=10s 660s "${cli[@]}" repair "$session" "$token" > "$output/repair.json"
else
  timeout 15s "${cli[@]}" interface-source "$session" "$token" > "$output/interface-source.json"
  interface=$(python3 -c 'import json,sys; print((json.load(sys.stdin).get("implementation") or {}).get("interface",""))' < "$output/interface-source.json")
  if [[ "$interface" == browser-ui || "$interface" == browser-static ]]; then
    timeout --kill-after=10s 180s bash scripts/runtime/run-ui-interface.sh "$output/interface-source.json" "$output/interface" > "$output/interface.json"
    timeout --kill-after=10s 660s "${compose[@]}" exec -T backend python -m dev_agent.features.verification.service prepare-ui "$session" "$token" < "$output/interface.json" > "$output/manifest.json"
  else
    timeout --kill-after=10s 660s "${cli[@]}" prepare "$session" "$token" > "$output/manifest.json"
  fi
  if [[ $(python3 -c 'import json,sys; print(json.load(sys.stdin).get("status",""))' < "$output/manifest.json") == held ]]; then
    finished=1
    exit 0
  fi
  timeout 15s "${cli[@]}" execution-input "$session" "$token" > "$output/generation.json"
  set +e
  timeout --kill-after=10s 240s bash scripts/runtime/run-generated.sh "$output/generation.json" "$output/execution" > "$output/execution.log" 2>&1
  execution_code=$?
  set -e
  # A broken build/startup cannot serve HTTP. Preserve that failure before trying an observer.
  execution_stage=$(cat "$output/execution/stage.txt" 2>/dev/null || true)
  observer_limit=180
  if [[ $(python3 -c 'import json,sys; print(json.load(sys.stdin)["plan"]["schema_version"])' < "$output/manifest.json") =~ ^[56]$ ]]; then
    observer_limit=420
  fi
  if [[ $execution_code == 0 || ( $execution_code == 1 && $execution_stage == tests ) ]]; then
    if ! timeout --kill-after=10s "${observer_limit}s" bash scripts/runtime/run-verification.sh "$output/manifest.json" "$output/runner" > "$output/observations.json"; then
      rm -f "$output/observations.json"
      # A genuine build/test failure still needs repair if the observer could not run.
      [[ $execution_code != 0 ]] || exit 1
    fi
  fi
  python3 - "$output" "$execution_code" <<'PYEXEC'
import json,sys
from pathlib import Path
root=Path(sys.argv[1]); source=json.loads((root/'generation.json').read_text())
stage=(root/'execution/stage.txt').read_text().strip() if (root/'execution/stage.txt').exists() else 'preparing'
log=(root/'execution.log').read_bytes()[:1048576].decode('utf-8',errors='ignore')
data={'run_id':source['execution']['id'],'stage':stage,'exit_code':int(sys.argv[2]),'log':log}
if (root/'observations.json').exists():
    data['observations']=json.loads((root/'observations.json').read_text())
(root/'execution-feedback.json').write_text(json.dumps(data))
PYEXEC
  timeout 15s "${compose[@]}" exec -T backend python -m dev_agent.features.verification.service execution-result "$session" "$token" < "$output/execution-feedback.json" > "$output/execution-result.json"
  if [[ $execution_code == 0 ]]; then
    timeout 15s "${compose[@]}" exec -T backend python -m dev_agent.features.verification.service finish "$session" "$token" < "$output/observations.json" > "$output/result.json"
  fi
fi
finished=1
