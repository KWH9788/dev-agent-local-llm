#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]] || { echo 'Usage: bash scripts/preview-worker.sh OUTPUT_ROOT' >&2; exit 2; }
cd "$(dirname "$0")/.."
exec python3 scripts/preview-worker.py "$1"
