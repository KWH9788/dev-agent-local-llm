#!/usr/bin/env bash
# Persistence across container recreation and offline 5-screen browser flow.
set -euo pipefail
[[ $# == 2 ]] || { echo 'Usage: persistence-and-ui.sh SCRATCH_DIR MODE' >&2; exit 2; }
scratch=$1
mode=$2

source "$(dirname "$0")/../lib/common.sh"
source "$(dirname "$0")/../lib/session.sh"
cd_repo_root

: "${HTTP_PORT:?Set HTTP_PORT}"

phase recreation
stop_dev_session "$scratch"
compose exec -T backend python -c 'from pathlib import Path; assert not list(Path("/tmp").glob("dev-agent-*.sock")), "Worker command channel survived session termination"'
compose down
compose up -d --wait --wait-timeout 180

compose exec -T backend python tests/probes/interview_http_probe.py http://frontend read
compose exec -T backend python tests/probes/requirements_http_probe.py http://frontend read
compose exec -T backend python tests/probes/generation_http_probe.py http://frontend read
for runtime in python-3.12-stdlib node-22-stdlib; do
  compose exec -T backend python tests/probes/execution_http_probe.py http://frontend read "$runtime" < "$scratch/$runtime.json"
done
for runtime in python-3.12-stdlib node-22-stdlib; do
  compose exec -T backend python tests/probes/verification_http_probe.py http://frontend delivered < "$scratch/verification-$runtime.json"
done
compose exec -T backend python tests/probes/browser_http_probe.py http://frontend delivered < "$scratch/browser.json"
compose exec -T backend python tests/probes/browser_http_probe.py http://frontend feedback-delivered < "$scratch/browser-feedback.json"

if [[ "$mode" == offline ]]; then
  phase research-screen-flow
  compose exec -d backend python tests/probes/requirements_http_probe.py http://frontend serve
  compose exec -d backend python tests/probes/generation_http_probe.py http://frontend serve
  wait_backend_ports 19091 19092
  docker run --rm --init --user "$(id -u):$(id -g)" --network host --cap-drop ALL \
    --security-opt no-new-privileges --shm-size 256m --pids-limit 256 --memory 1g --cpus 1 \
    -e HOME=/tmp -e "PRODUCT_URL=http://127.0.0.1:$HTTP_PORT" \
    -v "$PWD/tests/e2e/research_flow_browser.py:/probe.py:ro" "$BROWSER_IMAGE" /probe.py
fi
