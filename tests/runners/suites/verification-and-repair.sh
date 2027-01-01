#!/usr/bin/env bash
# QA engine E2E: HTTP/browser verification, execution repair, preview feedback, storage, bundle contract, and delivery.
set -euo pipefail
[[ $# == 1 ]] || { echo 'Usage: verification-and-repair.sh SCRATCH_DIR' >&2; exit 2; }
scratch=$1

source "$(dirname "$0")/../lib/common.sh"
source "$(dirname "$0")/../lib/session.sh"
cd_repo_root

: "${HTTP_PORT:?Set HTTP_PORT}"

phase http-verification-repair
compose exec -d backend python tests/probes/verification_http_probe.py http://frontend serve
wait_backend_ports 19092
for runtime in python-3.12-stdlib node-22-stdlib; do
  compose exec -T backend python tests/probes/verification_http_probe.py http://frontend seed "$runtime" > "$scratch/verification-$runtime.json"
  wait_probe "$scratch" compose exec -T backend python tests/probes/verification_http_probe.py http://frontend passed < "$scratch/verification-$runtime.json"
done

phase execution-failure-repair
for runtime in python-3.12-stdlib node-22-stdlib; do
  compose exec -T backend python tests/probes/execution_repair_http_probe.py http://frontend seed "$runtime" > "$scratch/repair-$runtime.json"
  wait_probe "$scratch" compose exec -T backend python tests/probes/execution_repair_http_probe.py http://frontend read "$runtime" < "$scratch/repair-$runtime.json"
done
compose exec -T backend python tests/probes/execution_repair_http_probe.py http://frontend seed python-3.12-stdlib verify > "$scratch/repair-build.json"
wait_probe "$scratch" compose exec -T backend python tests/probes/execution_repair_http_probe.py http://frontend read python-3.12-stdlib < "$scratch/repair-build.json"

compose exec -T backend python tests/probes/execution_repair_http_probe.py http://frontend seed node-22-stdlib broken-test > "$scratch/repair-test.json"
wait_probe "$scratch" compose exec -T backend python tests/probes/execution_repair_http_probe.py http://frontend read node-22-stdlib broken-test < "$scratch/repair-test.json"

phase browser-image
docker build -t "$BROWSER_IMAGE" -f config/browser/Dockerfile .

if [[ "${RUN_PUBLIC_DATA_TESTS:-0}" == 1 ]]; then
  bash "$(dirname "$0")/legacy-opt-in.sh" public-data
fi

phase browser-pipeline-preview
compose exec -T backend python tests/probes/browser_http_probe.py http://frontend seed-missing-script > "$scratch/browser-missing-script.json"
wait_probe "$scratch" compose exec -T backend python tests/probes/browser_http_probe.py http://frontend missing-script < "$scratch/browser-missing-script.json"
cat "$scratch/probe.log"
compose exec -T backend python tests/probes/browser_http_probe.py http://frontend seed > "$scratch/browser.json"
wait_probe "$scratch" compose exec -T backend python tests/probes/browser_http_probe.py http://frontend read < "$scratch/browser.json"
python3 tests/e2e/delivery/browser_delivery.py "$scratch/browser.json"

phase preview-feedback-repair
compose exec -T backend python tests/probes/browser_http_probe.py http://frontend seed-feedback > "$scratch/browser-feedback.json"
python3 tests/e2e/delivery/browser_delivery.py "$scratch/browser-feedback.json" submit-feedback
wait_probe "$scratch" compose exec -T backend python tests/probes/browser_http_probe.py http://frontend feedback < "$scratch/browser-feedback.json"
python3 tests/e2e/delivery/browser_delivery.py "$scratch/browser-feedback.json"

phase browser-storage-preview
storage_projects=$(compose exec -T backend python tests/probes/browser_storage_probe.py)
docker run --rm --init --user "$(id -u):$(id -g)" --network host --cap-drop ALL --security-opt no-new-privileges \
  --shm-size 256m --pids-limit 256 --memory 1g --cpus 1 -e HOME=/tmp -e "PRODUCT_URL=http://127.0.0.1:$HTTP_PORT" \
  -e "STORAGE_PROJECTS=$storage_projects" -v "$PWD/tests/e2e/delivery/browser_storage_preview.py:/probe.py:ro" \
  "$BROWSER_IMAGE" /probe.py

phase browser-bundle-contract
python3 tests/e2e/verification/bundle_docker.py

if [[ "${RUN_LEGACY_BROWSER_BASELINE:-0}" == 1 ]]; then
  bash "$(dirname "$0")/legacy-opt-in.sh" browser-baseline "$scratch"
fi

phase delivery
for runtime in python-3.12-stdlib node-22-stdlib; do
  python3 tests/e2e/delivery/delivery_docker.py "$scratch/verification-$runtime.json"
done
