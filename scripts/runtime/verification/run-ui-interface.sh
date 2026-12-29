#!/usr/bin/env bash
# Trusted interface discovery uses the same application-only extraction and isolated loopback boundary.
set -euo pipefail
[[ $(id -u) != 0 && ( $# == 2 || ( $# == 4 && $3 == --click ) ) ]] || {
  echo 'Usage (non-root): bash scripts/runtime/verification/run-ui-interface.sh generation.json NEW_DIRECTORY [--click REQ-ID:SCENARIO:STEP]' >&2; exit 2; }
source_file=$(realpath "$1")
output=$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve())' "$2")
[[ -f "$source_file" && ! -e "$output" ]] || exit 2
umask 077
mkdir "$output"
script_dir=$(cd "$(dirname "$0")" && pwd)
repo_root=$(cd "$script_dir/../../.." && pwd)
python_image='python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258'
browser_image=dev-agent-browser:1.56.0
restricted=(--read-only --cap-drop ALL --security-opt no-new-privileges --pids-limit 64
  --memory 256m --memory-swap 256m --cpus 1 --user "$(id -u):$(id -g)" --tmpfs /tmp:rw,nosuid,nodev,noexec,size=32m)
extract=(docker run --rm -i --network none "${restricted[@]}"
  -v "$repo_root/scripts/runtime/shared/extract-generated.py:/extract.py:ro" -v "$repo_root/src/backend/dev_agent/platform/shared/artifacts.py:/artifacts.py:ro"
  -v "$output:/output" --entrypoint python "$python_image" /extract.py)
runtime=$("${extract[@]}" --prepare-application < "$source_file")
case "$runtime" in
  python-3.12-stdlib) image=$python_image; executable=python; name=app.py ;;
  node-22-stdlib) image='node:22-bookworm-slim@sha256:c3de60bf2f9dd0ac6370e6117950ff62d6e339527e7472301c9c78a017978392'; executable=node; name=app.mjs ;;
  *) exit 2 ;;
esac
docker image inspect "$browser_image" >/dev/null 2>&1 || docker build -t "$browser_image" -f "$repo_root/config/browser/Dockerfile" "$repo_root" >&2
app=;probe=
cleanup() {
  [[ -z "$probe" ]] || docker rm -f "$probe" >/dev/null 2>&1 || true
  [[ -z "$app" ]] || docker rm -f "$app" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'exit 130' INT TERM
app=$(docker create --network none "${restricted[@]}" -e PYTHONDONTWRITEBYTECODE=1 -v "$output/application:/app:ro" \
  --workdir /app --entrypoint "$executable" "$image" "$name")
docker start "$app" >/dev/null
sleep 1
if [[ $(docker inspect --format '{{.State.Running}}' "$app") != true ]]; then
  if [[ $# == 4 ]]; then echo 'Click diagnostic: app not running' >&2; exit 1; fi
  printf '%s\n' '{"schema_version":1,"controls":[],"named_regions":[],"errors":["app_not_running"],"truncated":false}' > "$output/observed.json"
else
  probe=$(docker create -i --init --network "container:$app" --read-only --cap-drop ALL --security-opt no-new-privileges \
    --pids-limit 256 --memory 1g --memory-swap 1g --cpus 1 --user "$(id -u):$(id -g)" --shm-size 256m \
    --tmpfs /tmp:rw,nosuid,nodev,size=256m -e HOME=/tmp -v "$script_dir/probe-ui-interface.py:/probe.py:ro" \
    -v "$script_dir/button_action.py:/button_action.py:ro" \
    --entrypoint python "$browser_image" /probe.py "${3:+"$3"}")
  if [[ $# == 4 ]]; then
    timeout --kill-after=10s 690s python3 "$script_dir/relay-button.py" "$probe" "$source_file" "$4" > "$output/action.json"
    cat "$output/action.json"
    exit 0
  fi
  timeout 60s docker start -ai "$probe" < /dev/null > "$output/observed.json"
fi
python3 - "$source_file" "$output/observed.json" <<'PY'
import json,sys
source=json.load(open(sys.argv[1]));observed=json.load(open(sys.argv[2]))
from pathlib import Path
identity={'generation_id':source['id'],'files_sha256':source['files_sha256']}
buttons=observed.pop('buttons',None)
Path(sys.argv[2]).write_text(json.dumps(observed,ensure_ascii=False),encoding='utf-8')
complete=buttons is not None and not observed['errors'] and not observed['truncated']
Path(sys.argv[2]).with_name('buttons.json').write_text(json.dumps({
    **identity,'schema_version':1,'complete':complete,'elements':buttons if complete else []
},ensure_ascii=False),encoding='utf-8')
print(json.dumps({**observed,**identity},ensure_ascii=False))
PY
