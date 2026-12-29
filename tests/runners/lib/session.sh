# Shared host development session lifecycle and probe polling.
# State is passed explicitly via a scratch directory (no cross-file globals).

start_dev_session() {
  local scratch=$1
  local log="$scratch/development.log"
  local pid_file="$scratch/session.pid"
  DEV_AGENT_WORKSPACE_ROOT="${DEV_AGENT_WORKSPACE_ROOT:-$scratch/workspace}" \
    bash scripts/runtime/session/start-development.sh > "$log" 2>&1 &
  local pid=$!
  printf '%s\n' "$pid" > "$pid_file"
  for _ in $(seq 1 180); do
    kill -0 "$pid" || { cat "$log"; return 1; }
    if grep -q 'Development session ready:' "$log"; then
      return 0
    fi
    sleep 2
  done
  cat "$log"
  return 1
}

stop_dev_session() {
  local scratch=$1
  local pid_file="$scratch/session.pid"
  [[ -f "$pid_file" ]] || return 0
  local pid
  pid=$(cat "$pid_file")
  rm -f "$pid_file"
  if [[ -n "$pid" ]]; then
    kill -TERM "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
    for _ in $(seq 1 300); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.1
    done
  fi
}

wait_probe() {
  local scratch=$1
  shift
  local pid_file="$scratch/session.pid"
  local log="$scratch/development.log"
  local pid
  pid=$(cat "$pid_file")
  cat > "$scratch/probe-input.json"
  for _ in $(seq 1 240); do
    kill -0 "$pid" || { cat "$log"; return 1; }
    if "$@" < "$scratch/probe-input.json" > "$scratch/probe.log" 2>&1; then
      return 0
    fi
    sleep 2
  done
  cat "$log" "$scratch/probe.log"
  return 1
}

wait_backend_ports() {
  compose exec -T backend python - "$@" <<'PY'
import socket
import sys
import time

for port in (int(value) for value in sys.argv[1:]):
    for _ in range(40):
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=1):
                break
        except OSError:
            time.sleep(0.25)
    else:
        raise SystemExit(f'Model fixture did not start on port {port}')
PY
}
