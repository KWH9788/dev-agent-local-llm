#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]] || { echo 'Usage: bash scripts/runtime/preview/preview-worker.sh OUTPUT_ROOT' >&2; exit 2; }
cd "$(dirname "$0")/../../.."
exec python3 scripts/runtime/preview/preview-worker.py "$1"
