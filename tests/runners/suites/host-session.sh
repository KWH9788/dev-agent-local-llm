#!/usr/bin/env bash
# Host session lifecycle and preview wait contract tests (no Compose stack required).
set -euo pipefail
source "$(dirname "$0")/../lib/common.sh"
cd_repo_root

phase session-lifecycle
docker run --rm --read-only --network none --cap-drop ALL --security-opt no-new-privileges \
  --cpus 1 --memory 128m --pids-limit 64 --user "$(id -u):$(id -g)" -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$PWD/tests/e2e/delivery:/checks:ro" "$PYTHON_SLIM_IMAGE" python /checks/test_preview_wait.py
docker run --rm -v "$PWD:/source:ro" "$PYTHON_SLIM_IMAGE" python /source/tests/e2e/session/development_session.py
