#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-interview-test}"
[[ "$COMPOSE_PROJECT_NAME" == interview-test* ]] || { echo 'Use an interview-test* project'; exit 1; }
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-local-test-only}"
export BIND_ADDRESS=127.0.0.1
export HTTP_PORT="${HTTP_PORT:-18082}"
export PREVIEW_PORT="${PREVIEW_PORT:-18089}"
export CODE_MODEL_URL=http://127.0.0.1:19092/v1
export CODE_MODEL_ALLOWED_IP=127.0.0.1
mode=offline
if [[ "${TEST_LIVE_MODEL:-0}" == 1 ]]; then
  : "${DOCUMENT_MODEL_URL:?Set approved local model URL}"
  : "${DOCUMENT_MODEL_ALLOWED_IP:?Set approved local model IP}"
  mode=live
else
  export DOCUMENT_MODEL_URL=http://127.0.0.1:19091/v1
  export DOCUMENT_MODEL_ALLOWED_IP=127.0.0.1
fi
compose=(docker compose -f infra/compose/compose.yaml)
session_pid=
scratch=
cleanup() {
  exit_code=$?
  if [[ "$exit_code" -ne 0 && -n "$scratch" && -f "$scratch/development.log" ]]; then
    tail -n 80 "$scratch/development.log"
  fi
  if [[ -n "$session_pid" ]]; then kill -TERM "$session_pid" 2>/dev/null || true; wait "$session_pid" || true; fi
  "${compose[@]}" logs --no-color --tail 50
  "${compose[@]}" down --volumes
}
trap cleanup EXIT
docker run --rm -v "$PWD:/source:ro" python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258 python /source/tests/e2e/session/development_session.py
"${compose[@]}" config --quiet
"${compose[@]}" up -d --build --wait --wait-timeout 180
"${compose[@]}" exec -T backend python -m unittest discover -s tests/unit -p test_interview.py -v
"${compose[@]}" exec -T backend python -m unittest discover -s tests/unit -p test_model_runtime.py -v
"${compose[@]}" exec -T backend python -m unittest discover -s tests/unit -p test_requirements.py -v
"${compose[@]}" exec -T backend python -m unittest discover -s tests/unit -p test_approval.py -v
"${compose[@]}" exec -T backend python -m unittest discover -s tests/unit -p test_generation.py -v
"${compose[@]}" exec -T backend python -m unittest discover -s tests/unit -p test_ui_assets.py -v
"${compose[@]}" exec -T backend python -m unittest discover -s tests/unit -p test_browser.py -v
"${compose[@]}" exec -T backend python -m unittest discover -s tests/unit -p test_browser_state.py -v
"${compose[@]}" exec -T backend python -m unittest discover -s tests/unit -p test_execution.py -v
"${compose[@]}" exec -T backend python -m unittest discover -s tests/unit -p test_verification.py -v
"${compose[@]}" exec -T backend python -m unittest discover -s tests/unit -p test_day1.py -v
"${compose[@]}" exec -T backend python -m unittest discover -s tests/unit -p test_delivery.py -v
"${compose[@]}" exec -T backend python tests/probes/interview_http_probe.py http://frontend write "$mode"
"${compose[@]}" exec -T backend python tests/probes/requirements_http_probe.py http://frontend write "$mode"
"${compose[@]}" exec -T backend python tests/probes/generation_http_probe.py http://frontend write
scratch=$(mktemp -d)
bash scripts/runtime/start-development.sh > "$scratch/development.log" 2>&1 &
session_pid=$!
for attempt in $(seq 1 180); do
  kill -0 "$session_pid" || { cat "$scratch/development.log"; exit 1; }
  if grep -q 'Development session ready:' "$scratch/development.log"; then break; fi
  sleep 2
done
grep -q 'Development session ready:' "$scratch/development.log" || { cat "$scratch/development.log"; exit 1; }
wait_probe() {
  cat > "$scratch/probe-input.json"
  for attempt in $(seq 1 240); do
    kill -0 "$session_pid" || { cat "$scratch/development.log"; return 1; }
    if "$@" < "$scratch/probe-input.json" > "$scratch/probe.log" 2>&1; then return 0; fi
    sleep 2
  done
  cat "$scratch/development.log" "$scratch/probe.log"
  return 1
}
for runtime in python-3.12-stdlib node-22-stdlib; do
  "${compose[@]}" exec -T backend python tests/probes/execution_http_probe.py http://frontend seed "$runtime" > "$scratch/$runtime.json"
  wait_probe "${compose[@]}" exec -T backend python tests/probes/execution_http_probe.py http://frontend read "$runtime" < "$scratch/$runtime.json"
done
"${compose[@]}" exec -d backend python tests/probes/verification_http_probe.py http://frontend serve
for runtime in python-3.12-stdlib node-22-stdlib; do
  "${compose[@]}" exec -T backend python tests/probes/verification_http_probe.py http://frontend seed "$runtime" > "$scratch/verification-$runtime.json"
  wait_probe "${compose[@]}" exec -T backend python tests/probes/verification_http_probe.py http://frontend passed < "$scratch/verification-$runtime.json"
done
for runtime in python-3.12-stdlib node-22-stdlib; do
  "${compose[@]}" exec -T backend python tests/probes/execution_repair_http_probe.py http://frontend seed "$runtime" > "$scratch/repair-$runtime.json"
  wait_probe "${compose[@]}" exec -T backend python tests/probes/execution_repair_http_probe.py http://frontend read "$runtime" < "$scratch/repair-$runtime.json"
done
"${compose[@]}" exec -T backend python tests/probes/execution_repair_http_probe.py http://frontend seed python-3.12-stdlib verify > "$scratch/repair-build.json"
wait_probe "${compose[@]}" exec -T backend python tests/probes/execution_repair_http_probe.py http://frontend read python-3.12-stdlib < "$scratch/repair-build.json"
docker build -t dev-agent-browser:1.56.0 -f infra/browser/Dockerfile .
"${compose[@]}" exec -T backend python tests/probes/browser_http_probe.py http://frontend seed > "$scratch/browser.json"
wait_probe "${compose[@]}" exec -T backend python tests/probes/browser_http_probe.py http://frontend read < "$scratch/browser.json"
python3 tests/e2e/delivery/browser_delivery.py "$scratch/browser.json"
"${compose[@]}" exec -T backend python tests/probes/browser_http_probe.py http://frontend seed-feedback > "$scratch/browser-feedback.json"
python3 tests/e2e/delivery/browser_delivery.py "$scratch/browser-feedback.json" submit-feedback
wait_probe "${compose[@]}" exec -T backend python tests/probes/browser_http_probe.py http://frontend feedback < "$scratch/browser-feedback.json"
python3 tests/e2e/delivery/browser_delivery.py "$scratch/browser-feedback.json"
python3 tests/e2e/verification/browser_docker.py
for runtime in python-3.12-stdlib node-22-stdlib; do
  python3 tests/e2e/delivery/delivery_docker.py "$scratch/verification-$runtime.json"
done
kill -TERM "$session_pid"
wait "$session_pid"
session_pid=
"${compose[@]}" down
"${compose[@]}" up -d --wait --wait-timeout 180
"${compose[@]}" exec -T backend python tests/probes/interview_http_probe.py http://frontend read
"${compose[@]}" exec -T backend python tests/probes/requirements_http_probe.py http://frontend read
"${compose[@]}" exec -T backend python tests/probes/generation_http_probe.py http://frontend read
for runtime in python-3.12-stdlib node-22-stdlib; do
  "${compose[@]}" exec -T backend python tests/probes/execution_http_probe.py http://frontend read "$runtime" < "$scratch/$runtime.json"
done
for runtime in python-3.12-stdlib node-22-stdlib; do
  "${compose[@]}" exec -T backend python tests/probes/verification_http_probe.py http://frontend delivered < "$scratch/verification-$runtime.json"
done
"${compose[@]}" exec -T backend python tests/probes/browser_http_probe.py http://frontend delivered < "$scratch/browser.json"
"${compose[@]}" exec -T backend python tests/probes/browser_http_probe.py http://frontend feedback-delivered < "$scratch/browser-feedback.json"
rm -rf "$scratch"
echo "PASS: requirement drafts, interview storage, model boundaries, concurrency, HTTP and recreation ($mode)"
