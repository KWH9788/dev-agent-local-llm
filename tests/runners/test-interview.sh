#!/usr/bin/env bash
# Thin orchestrator for full product E2E verification.
# Owns test environment, ephemeral ports, Compose stack, scratch state, and cleanup;
# delegates domain assertions to cohesive scripts under tests/runners/suites/.
set -euo pipefail
runners_dir=$(cd "$(dirname "$0")" && pwd)
source "$runners_dir/lib/common.sh"
source "$runners_dir/lib/session.sh"
cd_repo_root

export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-interview-test}"
require_compose_project_prefix 'interview-test'
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-local-test-only}"
# Keep legacy engine regression coverage independent of the default QA engine.
export QA_NEXT_ACTIVE=0
export BIND_ADDRESS=127.0.0.1
export HTTP_PORT="${HTTP_PORT:-$(free_port)}"
export PREVIEW_PORT="${PREVIEW_PORT:-$(allocate_distinct_port "$HTTP_PORT")}"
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

scratch=$(mktemp -d)
cleanup() {
  local exit_code=$?
  if [[ "$exit_code" -ne 0 && -f "$scratch/development.log" ]]; then
    tail -n 80 "$scratch/development.log"
  fi
  stop_dev_session "$scratch"
  compose logs --no-color --tail 50 || true
  compose down --volumes || true
  rm -rf "$scratch"
}
trap cleanup EXIT

bash "$runners_dir/suites/host-session.sh"
compose config --quiet

phase build-start
if [[ "${RUN_LEGACY_QA_PROTOTYPES:-0}" == 1 ]]; then
  bash "$runners_dir/suites/legacy-opt-in.sh" pre-stack
fi
compose up -d --build --wait --wait-timeout 180

bash "$runners_dir/suites/backend-unit.sh"
bash "$runners_dir/suites/qa-next.sh"
bash "$runners_dir/suites/core-api-and-execution.sh" "$scratch" "$mode"
bash "$runners_dir/suites/verification-and-repair.sh" "$scratch"
bash "$runners_dir/suites/persistence-and-ui.sh" "$scratch" "$mode"

phase completed
echo "PASS: requirement drafts, interview storage, model boundaries, concurrency, HTTP and recreation ($mode)"
