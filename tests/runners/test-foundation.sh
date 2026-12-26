#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
# Only a dedicated test project may be stopped or have its test volume removed.
bash -n scripts/runtime/deploy-service.sh
if bash scripts/runtime/deploy-service.sh invalid /tmp/must-not-create-deployment; then
  echo 'Invalid deployment revision must be rejected'; exit 1
fi
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-foundation-test}"
[[ "$COMPOSE_PROJECT_NAME" == foundation-test* ]] || { echo 'Use a foundation-test* project'; exit 1; }
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-local-test-only}"
export BIND_ADDRESS=127.0.0.1
export HTTP_PORT="${HTTP_PORT:-18080}"
# Deterministic CI: no connection to a real model or developer-provided endpoint.
export APP_REVISION=0123456789abcdef0123456789abcdef01234567
export DOCUMENT_MODEL_URL=
export DOCUMENT_MODEL_ALLOWED_IP=
compose=(docker compose -f config/compose/compose.yaml)
cleanup() {
  "${compose[@]}" logs --no-color --tail 100
  "${compose[@]}" down --volumes
}
trap cleanup EXIT
"${compose[@]}" config --quiet
docker run --rm --network none -v "$PWD/tests/e2e/verification:/checks:ro" \
  python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258 \
  python -B /checks/test_qa_baseline.py -v
"${compose[@]}" up --build --wait --wait-timeout 180
"${compose[@]}" exec -T backend python -m unittest discover -s tests -p test_health.py -v
"${compose[@]}" exec -T backend python tests/probes/status_http_probe.py normal
curl --fail --max-time 10 "http://127.0.0.1:$HTTP_PORT/" | grep -q 'id="root"'
curl --fail --max-time 10 "http://127.0.0.1:$HTTP_PORT/api/health/ready"
for expected in passed failed; do
  network="${COMPOSE_PROJECT_NAME}_default"
  [[ "$expected" != failed ]] || network=none
  docker run --rm --network "$network" \
    -e OBSERVATION_SECONDS=2 -e OBSERVATION_INTERVAL=1 -e EXPECTED="$expected" \
    -v "$PWD/tests/runners/observe-foundation.py:/observe.py:ro" \
    python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258 \
    sh -c 'python /observe.py && python -c "import json, os; assert json.load(open(\"/evidence/summary.json\"))[\"status\"] == os.environ[\"EXPECTED\"]"'
done
"${compose[@]}" exec -T backend python tests/probes/storage_probe.py write
"${compose[@]}" stop db
status=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "http://127.0.0.1:$HTTP_PORT/api/health/ready")
[[ "$status" == 503 ]] || { echo "Expected DB outage 503, got $status"; exit 1; }
curl --fail --max-time 10 "http://127.0.0.1:$HTTP_PORT/api/health/live"
"${compose[@]}" exec -T backend python tests/probes/status_http_probe.py outage
"${compose[@]}" up --wait --wait-timeout 120
"${compose[@]}" down
"${compose[@]}" up --wait --wait-timeout 120
"${compose[@]}" exec -T backend python tests/probes/storage_probe.py read
curl --fail --max-time 10 "http://127.0.0.1:$HTTP_PORT/api/health/ready"
echo 'PASS: health, database outage/recovery, container recreation and persisted data'
