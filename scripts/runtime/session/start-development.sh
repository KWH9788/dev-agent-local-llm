#!/usr/bin/env bash
# One foreground development session owns both host workers; no service installation.
set -euo pipefail
cd "$(dirname "$0")/../../.."
[[ $# == 0 ]] || { echo 'Usage: bash scripts/runtime/session/start-development.sh' >&2; exit 2; }
[[ $(uname -s) == Linux ]] || { echo "Run this session on the Linux Docker host (DGX)." >&2; exit 2; }
for command in docker python3 timeout realpath; do command -v "$command" >/dev/null; done
exec python3 scripts/runtime/session/development-session.py
