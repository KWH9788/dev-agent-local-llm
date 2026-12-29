#!/usr/bin/env bash
# Customer code and the HTTP observer have separate PID/mount namespaces and users.
set -euo pipefail
[[ $# == 2 && $(id -u) != 0 ]] || { echo 'Usage (non-root): bash scripts/runtime/verification/run-verification.sh manifest.json NEW_DIRECTORY' >&2; exit 2; }
umask 077
manifest=$(realpath "$1")
output=$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve())' "$2")
[[ -f "$manifest" && ! -e "$output" ]] || exit 2
mkdir "$output"
script_dir=$(cd "$(dirname "$0")" && pwd)
repo_root=$(cd "$script_dir/../../.." && pwd)
module_dir="$repo_root/src/backend/dev_agent"
python_image='python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258'
restricted=(--read-only --cap-drop ALL --security-opt no-new-privileges --pids-limit 64
  --memory 256m --memory-swap 256m --cpus 1 --user "$(id -u):$(id -g)"
  --tmpfs /tmp:rw,nosuid,nodev,noexec,size=32m)
# The bundle validator uses pydantic in the backend image; no customer files run there.
backend_image=$(docker compose -f "$repo_root/config/compose/compose.yaml" images -q backend | head -n 1)
[[ -n "$backend_image" ]] || { echo 'Build the backend Compose image first' >&2; exit 2; }
bundle=(docker run --rm -i --network none "${restricted[@]}"
  --mount "type=bind,src=$script_dir/verification-bundle.py,dst=/bundle.py,readonly"
  --mount "type=bind,src=$module_dir/platform/shared/artifacts.py,dst=/artifacts.py,readonly"
  --mount "type=bind,src=$module_dir/engines/qa/verification/verification_plan.py,dst=/verification_plan.py,readonly"
  --mount "type=bind,src=$output,dst=/output" --entrypoint python "$backend_image" /bundle.py)
"${bundle[@]}" prepare < "$manifest" > "$output/prepared.json"
read -r runtime interface count < <(python3 -c 'import json,sys; p=json.load(sys.stdin); print(p["runtime"],p["interface"],p["count"])' < "$output/prepared.json")
probe_image=$python_image
probe_source=probe-verification.py
budget=120
if [[ "$interface" == browser ]]; then
  probe_image=dev-agent-browser:1.56.0
  probe_source=probe-browser.py
  budget=300
  docker image inspect "$probe_image" >/dev/null 2>&1 || docker build -t "$probe_image" -f "$repo_root/config/browser/Dockerfile" "$repo_root" >&2
fi
case "$runtime" in
  python-3.12-stdlib) image=$python_image; executable=python; name=app.py ;;
  node-22-stdlib)
    image='node:22-bookworm-slim@sha256:c3de60bf2f9dd0ac6370e6117950ff62d6e339527e7472301c9c78a017978392'
    executable=node; name=app.mjs ;;
  *) exit 2 ;;
esac
docker image inspect "$image" >/dev/null 2>&1 || docker pull "$image" >&2
docker image inspect "$python_image" >/dev/null 2>&1 || docker pull "$python_image" >&2
app=
probe=
cleanup() {
  [[ -z "$probe" ]] || docker rm -f "$probe" >/dev/null 2>&1 || true
  [[ -z "$app" ]] || docker rm -f "$app" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'exit 130' INT TERM
: > "$output/runner.log"
begin=$SECONDS
for ((index=0; index<count; index++)); do
  (( SECONDS - begin < budget )) || { echo 'Independent verification exceeded its time budget' >&2; exit 124; }
  python3 - "$output/prepared.json" "$index" <<'PYCASE' > "$output/input.json"
import json,sys
with open(sys.argv[1]) as source:
    print(json.dumps(json.load(source)['cases'][int(sys.argv[2])],ensure_ascii=False))
PYCASE
  app=$(docker create --network none "${restricted[@]}" -e PYTHONDONTWRITEBYTECODE=1 \
    --mount "type=bind,src=$output/application,dst=/app,readonly" --workdir /app \
    --entrypoint "$executable" "$image" "$name")
  docker start "$app" >/dev/null
  # A sidecar can only reach this app's loopback namespace. It cannot see its files or processes.
  if [[ "$interface" == browser ]]; then
    probe=$(docker create -i --init --network "container:$app" --read-only --cap-drop ALL \
      --security-opt no-new-privileges --pids-limit 256 --memory 1g --memory-swap 1g --cpus 1 \
      --user "$(id -u):$(id -g)" --shm-size 256m --tmpfs /tmp:rw,nosuid,nodev,size=256m -e HOME=/tmp \
      --mount "type=bind,src=$script_dir/$probe_source,dst=/probe.py,readonly" \
      --mount "type=bind,src=$script_dir/probe-verification.py,dst=/http_probe.py,readonly" \
      --entrypoint python "$probe_image" /probe.py)
  else
    probe=$(docker create -i --network "container:$app" "${restricted[@]}" \
      --mount "type=bind,src=$script_dir/$probe_source,dst=/probe.py,readonly" \
      --entrypoint python "$probe_image" /probe.py)
  fi
  remaining=$((budget - SECONDS + begin))
  timeout "${remaining}s" docker start -ai "$probe" < "$output/input.json" > "$output/case-$index.json"
  docker logs "$app" 2>&1 | head -c 16384 >> "$output/runner.log" || true
  printf '\nObserved case %s in isolated app %s\n' "$index" "$app" >> "$output/runner.log"
  cleanup
  app=; probe=
done
"${bundle[@]}" evidence < "$manifest" > "$output/evidence.json"
cat "$output/evidence.json"
