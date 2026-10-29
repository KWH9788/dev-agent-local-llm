#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-interview-test}"
[[ "$COMPOSE_PROJECT_NAME" == interview-test* ]] || { echo 'Use an interview-test* project'; exit 1; }
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-local-test-only}"
export BIND_ADDRESS=127.0.0.1
export HTTP_PORT="${HTTP_PORT:-18082}"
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
cleanup() {
  "${compose[@]}" logs --no-color --tail 50
  "${compose[@]}" down --volumes
}
trap cleanup EXIT
"${compose[@]}" config --quiet
"${compose[@]}" up -d --build --wait --wait-timeout 180
"${compose[@]}" exec -T backend python -m unittest discover -s tests -p test_interview.py -v
"${compose[@]}" exec -T backend python -m unittest discover -s tests -p test_requirements.py -v
"${compose[@]}" exec -T backend python -m unittest discover -s tests -p test_approval.py -v
"${compose[@]}" exec -T backend python -m unittest discover -s tests -p test_generation.py -v
"${compose[@]}" exec -T backend python tests/interview_http_probe.py http://frontend write "$mode"
"${compose[@]}" exec -T backend python tests/requirements_http_probe.py http://frontend write "$mode"
"${compose[@]}" exec -T backend python tests/generation_http_probe.py http://frontend write
"${compose[@]}" down
"${compose[@]}" up -d --wait --wait-timeout 180
"${compose[@]}" exec -T backend python tests/interview_http_probe.py http://frontend read
"${compose[@]}" exec -T backend python tests/requirements_http_probe.py http://frontend read
"${compose[@]}" exec -T backend python tests/generation_http_probe.py http://frontend read
echo "PASS: requirement drafts, interview storage, model boundaries, concurrency, HTTP and recreation ($mode)"
