#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
# The trusted host manager itself uses only the host standard library.
export PYTHONPATH="$PWD/backend/src"
python3 tests/e2e/models/model_manager_install.py
python3 tests/e2e/models/model_lifecycle_docker.py
