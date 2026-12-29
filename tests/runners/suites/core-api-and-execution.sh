#!/usr/bin/env bash
# Requirements + Development engine E2E: interview, drafts, generation, workers, and isolated execution.
set -euo pipefail
[[ $# == 2 ]] || { echo 'Usage: core-api-and-execution.sh SCRATCH_DIR MODE' >&2; exit 2; }
scratch=$1
mode=$2

source "$(dirname "$0")/../lib/common.sh"
source "$(dirname "$0")/../lib/session.sh"
cd_repo_root

phase interview-requirements-generation-http
compose exec -T backend python tests/probes/interview_http_probe.py http://frontend write "$mode"
compose exec -T backend python tests/probes/requirements_http_probe.py http://frontend write "$mode"
compose exec -T backend python tests/probes/generation_http_probe.py http://frontend write

phase workers-start
start_dev_session "$scratch"

phase generated-execution
for runtime in python-3.12-stdlib node-22-stdlib; do
  compose exec -T backend python tests/probes/execution_http_probe.py http://frontend seed "$runtime" > "$scratch/$runtime.json"
  wait_probe "$scratch" compose exec -T backend python tests/probes/execution_http_probe.py http://frontend read "$runtime" < "$scratch/$runtime.json"
done
