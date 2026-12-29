#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-interview-test}"
[[ "$COMPOSE_PROJECT_NAME" == interview-test* ]] || { echo 'Use an interview-test* project'; exit 1; }
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-local-test-only}"
# Keep legacy engine regression coverage independent of the default QA engine.
export QA_NEXT_ACTIVE=0
export BIND_ADDRESS=127.0.0.1
free_port() {
  python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()'
}
export HTTP_PORT="${HTTP_PORT:-$(free_port)}"
if [[ -z "${PREVIEW_PORT:-}" ]]; then
  PREVIEW_PORT=$(free_port)
  while [[ "$PREVIEW_PORT" == "$HTTP_PORT" ]]; do PREVIEW_PORT=$(free_port); done
  export PREVIEW_PORT
fi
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
compose=(docker compose -f config/compose/compose.yaml)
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
phase() { printf 'CI_PHASE %s %s\n' "$1" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >&2; }
phase session-lifecycle
docker run --rm --read-only --network none --cap-drop ALL --security-opt no-new-privileges \
  --cpus 1 --memory 128m --pids-limit 64 --user "$(id -u):$(id -g)" -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$PWD/tests/e2e/delivery:/checks:ro" python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258 python /checks/test_preview_wait.py
docker run --rm -v "$PWD:/source:ro" python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258 python /source/tests/e2e/session/development_session.py
"${compose[@]}" config --quiet
phase build-start
if [[ "${RUN_LEGACY_QA_PROTOTYPES:-0}" == 1 ]]; then
  docker build -f config/qa/Hurl.Dockerfile -t "$COMPOSE_PROJECT_NAME-qa-hurl" .
  docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
    --memory 256m --pids-limit 64 --tmpfs /tmp:rw,noexec,nosuid,size=16m \
    -v "$PWD/tests/backend/unit/qa/test_qa_engines.py:/app/test_qa_engines.py:ro" \
    "$COMPOSE_PROJECT_NAME-qa-hurl" python -m unittest -v test_qa_engines
  docker build -f config/qa/Browser.Dockerfile -t "$COMPOSE_PROJECT_NAME-qa-browser" config/qa
  docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
    --memory 1g --pids-limit 256 --tmpfs /tmp:rw,nosuid,size=256m \
    -v "$PWD/tests/runtime/test_qa_browser.py:/opt/pilot/test_browser.py:ro" \
    "$COMPOSE_PROJECT_NAME-qa-browser" python test_browser.py
fi
"${compose[@]}" up -d --build --wait --wait-timeout 180
phase backend-tests
"${compose[@]}" exec -T backend python -m unittest -v \
  tests.unit.qa.test_next_execution tests.unit.qa.test_next_planner tests.unit.qa.test_next_http tests.unit.qa.test_next_reports tests.unit.qa.test_next_worker \
  tests.unit.qa.test_qa_adapter tests.unit.qa.test_qa_runner \
  tests.unit.requirements.test_interview tests.unit.platform.test_model_runtime tests.unit.requirements.test_requirements tests.unit.requirements.test_approval \
  tests.unit.development.test_generation tests.unit.development.test_ui_assets tests.unit.qa.test_browser tests.unit.qa.test_browser_state \
  tests.unit.development.test_execution tests.unit.qa.test_verification tests.unit.development.test_day1 tests.unit.qa.test_delivery \
  tests.unit.platform.test_worker_poll tests.unit.platform.test_worker_command tests.unit.development.test_official_docs
phase qa-next-orchestration
docker build -f config/qa/NextBrowser.Dockerfile -t "$COMPOSE_PROJECT_NAME-next-browser" .
docker build -f config/qa/NextHurl.Dockerfile -t "$COMPOSE_PROJECT_NAME-next-hurl" .
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  --memory 256m --pids-limit 64 --tmpfs /tmp:rw,noexec,nosuid,size=16m \
  --user "$(id -u):$(id -g)" -e PYTHONPATH=/app/src:/scripts/runtime:/tests/runtime \
  -v "$PWD/scripts/runtime:/scripts/runtime:ro" -v "$PWD/tests/runtime:/tests/runtime:ro" "$("${compose[@]}" images -q backend)" \
  python -m unittest -v test_qa_sandbox test_qa_next_worker
# Refuse an existing database. Only this disposable interview-test volume owns the probe.
"${compose[@]}" exec -T db createdb -U dev_agent qa_next_test
"${compose[@]}" exec -T -e PGDATABASE=qa_next_test backend python tests/probes/next_qa_probe.py
phase interview-requirements-generation-http
"${compose[@]}" exec -T backend python tests/probes/interview_http_probe.py http://frontend write "$mode"
"${compose[@]}" exec -T backend python tests/probes/requirements_http_probe.py http://frontend write "$mode"
"${compose[@]}" exec -T backend python tests/probes/generation_http_probe.py http://frontend write
phase workers-start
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
phase generated-execution
for runtime in python-3.12-stdlib node-22-stdlib; do
  "${compose[@]}" exec -T backend python tests/probes/execution_http_probe.py http://frontend seed "$runtime" > "$scratch/$runtime.json"
  wait_probe "${compose[@]}" exec -T backend python tests/probes/execution_http_probe.py http://frontend read "$runtime" < "$scratch/$runtime.json"
done
phase http-verification-repair
"${compose[@]}" exec -d backend python tests/probes/verification_http_probe.py http://frontend serve
for runtime in python-3.12-stdlib node-22-stdlib; do
  "${compose[@]}" exec -T backend python tests/probes/verification_http_probe.py http://frontend seed "$runtime" > "$scratch/verification-$runtime.json"
  wait_probe "${compose[@]}" exec -T backend python tests/probes/verification_http_probe.py http://frontend passed < "$scratch/verification-$runtime.json"
done
phase execution-failure-repair
for runtime in python-3.12-stdlib node-22-stdlib; do
  "${compose[@]}" exec -T backend python tests/probes/execution_repair_http_probe.py http://frontend seed "$runtime" > "$scratch/repair-$runtime.json"
  wait_probe "${compose[@]}" exec -T backend python tests/probes/execution_repair_http_probe.py http://frontend read "$runtime" < "$scratch/repair-$runtime.json"
done
"${compose[@]}" exec -T backend python tests/probes/execution_repair_http_probe.py http://frontend seed python-3.12-stdlib verify > "$scratch/repair-build.json"
wait_probe "${compose[@]}" exec -T backend python tests/probes/execution_repair_http_probe.py http://frontend read python-3.12-stdlib < "$scratch/repair-build.json"
phase browser-image
docker build -t dev-agent-browser:1.56.0 -f config/browser/Dockerfile .
if [[ "${RUN_PUBLIC_DATA_TESTS:-0}" == 1 ]]; then
  phase preview-public-api
  docker run --rm --init --network none --user "$(id -u):$(id -g)" --cap-drop ALL \
    --security-opt no-new-privileges --shm-size 256m -e HOME=/tmp -v "$PWD:/source:ro" \
    dev-agent-browser:1.56.0 /source/tests/e2e/delivery/test_world_bank_preview.py
  docker run --rm --init --network none --user "$(id -u):$(id -g)" --cap-drop ALL \
    --security-opt no-new-privileges --shm-size 256m -e HOME=/tmp -v "$PWD:/source:ro" \
    dev-agent-browser:1.56.0 /source/tests/e2e/verification/test_public_data_browser.py
fi
phase browser-pipeline-preview
"${compose[@]}" exec -T backend python tests/probes/browser_http_probe.py http://frontend seed-missing-script > "$scratch/browser-missing-script.json"
wait_probe "${compose[@]}" exec -T backend python tests/probes/browser_http_probe.py http://frontend missing-script < "$scratch/browser-missing-script.json"
cat "$scratch/probe.log"
"${compose[@]}" exec -T backend python tests/probes/browser_http_probe.py http://frontend seed > "$scratch/browser.json"
wait_probe "${compose[@]}" exec -T backend python tests/probes/browser_http_probe.py http://frontend read < "$scratch/browser.json"
python3 tests/e2e/delivery/browser_delivery.py "$scratch/browser.json"
phase preview-feedback-repair
"${compose[@]}" exec -T backend python tests/probes/browser_http_probe.py http://frontend seed-feedback > "$scratch/browser-feedback.json"
python3 tests/e2e/delivery/browser_delivery.py "$scratch/browser-feedback.json" submit-feedback
wait_probe "${compose[@]}" exec -T backend python tests/probes/browser_http_probe.py http://frontend feedback < "$scratch/browser-feedback.json"
python3 tests/e2e/delivery/browser_delivery.py "$scratch/browser-feedback.json"
phase browser-storage-preview
storage_projects=$("${compose[@]}" exec -T backend python tests/probes/browser_storage_probe.py)
docker run --rm --init --user "$(id -u):$(id -g)" --network host --cap-drop ALL --security-opt no-new-privileges \
  --shm-size 256m --pids-limit 256 --memory 1g --cpus 1 -e HOME=/tmp -e "PRODUCT_URL=http://127.0.0.1:$HTTP_PORT" \
  -e "STORAGE_PROJECTS=$storage_projects" -v "$PWD/tests/e2e/delivery/browser_storage_preview.py:/probe.py:ro" \
  dev-agent-browser:1.56.0 /probe.py
phase browser-bundle-contract
python3 tests/e2e/verification/bundle_docker.py
if [[ "${RUN_LEGACY_BROWSER_BASELINE:-0}" == 1 ]]; then
  phase browser-discrimination
  docker run --rm --network none -v "$PWD/tests/e2e/verification:/checks:ro" \
    python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258 \
    python -B /checks/test_qa_baseline.py -v
  docker run --rm --init --network none --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
    --shm-size 256m --pids-limit 256 --memory 1g --cpus 1 -e HOME=/tmp \
    -v "$PWD/scripts/runtime/button_action.py:/button_action.py:ro" \
    -v "$PWD/tests/e2e/verification/live_button.py:/test.py:ro" dev-agent-browser:1.56.0 /test.py
  baseline_dir=${BROWSER_TEST_EVIDENCE:-"$scratch/baseline"}
  BROWSER_TEST_EVIDENCE="$baseline_dir" QA_REPEAT_ONLY=0 python3 tests/e2e/verification/browser_docker.py
  if [[ -z "${BROWSER_TEST_VARIANT:-}" && "${QA_REPEAT:-0}" == 1 ]]; then
    BROWSER_TEST_EVIDENCE="$baseline_dir/repeat" QA_REPEAT_ONLY=1 python3 tests/e2e/verification/browser_docker.py
    python3 tests/e2e/verification/qa_repeat.py "$baseline_dir/qa-baseline.json" "$baseline_dir/repeat/qa-baseline.json"
  fi
fi
phase delivery
for runtime in python-3.12-stdlib node-22-stdlib; do
  python3 tests/e2e/delivery/delivery_docker.py "$scratch/verification-$runtime.json"
done
phase recreation
kill -TERM "$session_pid"
wait "$session_pid"
session_pid=
"${compose[@]}" exec -T backend python -c 'from pathlib import Path; assert not list(Path("/tmp").glob("dev-agent-*.sock")), "Worker command channel survived session termination"'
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
if [[ "$mode" == offline ]]; then
  phase research-screen-flow
  "${compose[@]}" exec -d backend python tests/probes/requirements_http_probe.py http://frontend serve
  "${compose[@]}" exec -d backend python tests/probes/generation_http_probe.py http://frontend serve
  "${compose[@]}" exec -T backend python - <<'PY'
import socket
import time

for port in (19091, 19092):
    for attempt in range(40):
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=1):
                break
        except OSError:
            time.sleep(0.25)
    else:
        raise SystemExit(f'Model fixture did not start on port {port}')
PY
  docker run --rm --init --user "$(id -u):$(id -g)" --network host --cap-drop ALL \
    --security-opt no-new-privileges --shm-size 256m --pids-limit 256 --memory 1g --cpus 1 \
    -e HOME=/tmp -e "PRODUCT_URL=http://127.0.0.1:$HTTP_PORT" \
    -v "$PWD/tests/e2e/research_flow_browser.py:/probe.py:ro" dev-agent-browser:1.56.0 /probe.py
fi
phase completed
rm -rf "$scratch"
echo "PASS: requirement drafts, interview storage, model boundaries, concurrency, HTTP and recreation ($mode)"
