#!/usr/bin/env bash
# Default independent QA engine (qa_next) images, worker sandbox, and DB probe.
set -euo pipefail
source "$(dirname "$0")/../lib/common.sh"
cd_repo_root

: "${COMPOSE_PROJECT_NAME:?Set COMPOSE_PROJECT_NAME}"

phase qa-next-orchestration
docker build -f config/qa/NextBrowser.Dockerfile -t "$COMPOSE_PROJECT_NAME-next-browser" .
docker build -f config/qa/NextHurl.Dockerfile -t "$COMPOSE_PROJECT_NAME-next-hurl" .
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  --memory 256m --pids-limit 64 --tmpfs /tmp:rw,noexec,nosuid,size=16m \
  --user "$(id -u):$(id -g)" -e PYTHONPATH=/app/src:/scripts/runtime/qa-next:/tests/runtime \
  -v "$PWD/scripts/runtime/preview:/scripts/runtime/preview:ro" \
  -v "$PWD/scripts/runtime/qa-next:/scripts/runtime/qa-next:ro" -v "$PWD/tests/runtime:/tests/runtime:ro" "$(compose images -q backend)" \
  python -m unittest -v test_qa_sandbox test_qa_next_worker
# Refuse an existing database. Only this disposable test volume owns the probe.
compose exec -T db createdb -U dev_agent qa_next_test
compose exec -T -e PGDATABASE=qa_next_test backend python tests/probes/next_qa_probe.py
