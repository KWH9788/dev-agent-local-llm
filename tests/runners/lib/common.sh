# Shared CI runner primitives: paths, Compose invocation, ephemeral ports, and logging.
# Intended to be sourced by runner entrypoints and domain suites.

readonly PYTHON_SLIM_IMAGE='python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258'
readonly BROWSER_IMAGE='dev-agent-browser:1.56.0'
readonly COMPOSE_FILE='config/compose/compose.yaml'

cd_repo_root() {
  local lib_dir
  lib_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
  cd "$lib_dir/../../.."
}

compose() {
  docker compose -f "$COMPOSE_FILE" "$@"
}

require_compose_project_prefix() {
  local prefix=$1
  [[ "${COMPOSE_PROJECT_NAME:-}" == "$prefix"* ]] || {
    echo "Use a ${prefix}* COMPOSE_PROJECT_NAME" >&2
    exit 1
  }
}

free_port() {
  python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()'
}

allocate_distinct_port() {
  local avoid=$1
  local candidate
  candidate=$(free_port)
  while [[ "$candidate" == "$avoid" ]]; do
    candidate=$(free_port)
  done
  printf '%s\n' "$candidate"
}

phase() {
  printf 'CI_PHASE %s %s\n' "$1" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >&2
}
