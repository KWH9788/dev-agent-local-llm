#!/usr/bin/env bash
# Explicit opt-in legacy and paused suites kept outside the default PR CI path.
set -euo pipefail
[[ $# -ge 1 ]] || { echo 'Usage: legacy-opt-in.sh {pre-stack|public-data|browser-baseline} [SCRATCH_DIR]' >&2; exit 2; }
stage=$1
scratch=${2:-}

source "$(dirname "$0")/../lib/common.sh"
cd_repo_root

case "$stage" in
  pre-stack)
    : "${COMPOSE_PROJECT_NAME:?Set COMPOSE_PROJECT_NAME}"
    phase legacy-qa-prototypes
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
    ;;
  public-data)
    phase preview-public-api
    docker run --rm --init --network none --user "$(id -u):$(id -g)" --cap-drop ALL \
      --security-opt no-new-privileges --shm-size 256m -e HOME=/tmp -v "$PWD:/source:ro" \
      "$BROWSER_IMAGE" /source/tests/e2e/delivery/test_world_bank_preview.py
    docker run --rm --init --network none --user "$(id -u):$(id -g)" --cap-drop ALL \
      --security-opt no-new-privileges --shm-size 256m -e HOME=/tmp -v "$PWD:/source:ro" \
      "$BROWSER_IMAGE" /source/tests/e2e/verification/test_public_data_browser.py
    ;;
  browser-baseline)
    [[ -n "$scratch" ]] || { echo 'browser-baseline requires SCRATCH_DIR' >&2; exit 2; }
    phase browser-discrimination
    docker run --rm --network none -v "$PWD/tests/e2e/verification:/checks:ro" \
      "$PYTHON_SLIM_IMAGE" python -B /checks/test_qa_baseline.py -v
    docker run --rm --init --network none --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges \
      --shm-size 256m --pids-limit 256 --memory 1g --cpus 1 -e HOME=/tmp \
      -v "$PWD/scripts/runtime/verification/button_action.py:/button_action.py:ro" \
      -v "$PWD/tests/e2e/verification/live_button.py:/test.py:ro" "$BROWSER_IMAGE" /test.py
    baseline_dir=${BROWSER_TEST_EVIDENCE:-"$scratch/baseline"}
    BROWSER_TEST_EVIDENCE="$baseline_dir" QA_REPEAT_ONLY=0 python3 tests/e2e/verification/browser_docker.py
    if [[ -z "${BROWSER_TEST_VARIANT:-}" && "${QA_REPEAT:-0}" == 1 ]]; then
      BROWSER_TEST_EVIDENCE="$baseline_dir/repeat" QA_REPEAT_ONLY=1 python3 tests/e2e/verification/browser_docker.py
      python3 tests/e2e/verification/qa_repeat.py "$baseline_dir/qa-baseline.json" "$baseline_dir/repeat/qa-baseline.json"
    fi
    ;;
  *)
    echo "Unknown legacy-opt-in stage: $stage" >&2
    exit 2
    ;;
esac
