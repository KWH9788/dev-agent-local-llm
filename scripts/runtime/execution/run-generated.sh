#!/usr/bin/env bash
# Compile, start and test one immutable generation in restricted containers.
set -euo pipefail
[[ $# == 2 ]] || { echo 'Usage: bash scripts/runtime/execution/run-generated.sh generation.json NEW_OUTPUT_DIRECTORY' >&2; exit 2; }
[[ $(id -u) != 0 ]] || { echo 'Run as a non-root user with Docker access' >&2; exit 2; }
umask 077
artifact=$(realpath "$1")
output=$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve())' "$2")
[[ -f "$artifact" && ! -e "$output" ]] || { echo 'Input must exist and output must be a new directory' >&2; exit 2; }
mkdir "$output"
chmod 700 "$output"
script_dir=$(cd "$(dirname "$0")" && pwd)
repo_root=$(cd "$script_dir/../../.." && pwd)
python_image='python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258'
artifact_module="$repo_root/src/backend/dev_agent/platform/shared/artifacts.py"
extract=(docker run --rm -i --network none --read-only --cap-drop ALL --security-opt no-new-privileges
  --pids-limit 32 --memory 128m --cpus 1 --user "$(id -u):$(id -g)"
  --mount "type=bind,src=$output,dst=/output"
  --mount "type=bind,src=$repo_root/scripts/runtime/shared/extract-generated.py,dst=/extract.py,readonly"
  --mount "type=bind,src=$artifact_module,dst=/artifacts.py,readonly"
  --entrypoint python "$python_image" /extract.py)
runtime=$("${extract[@]}" --prepare < "$artifact")
node_image='node:22-bookworm-slim@sha256:c3de60bf2f9dd0ac6370e6117950ff62d6e339527e7472301c9c78a017978392'
case "$runtime" in
  python-3.12-stdlib) image=$python_image; executable=python; runner="$script_dir/check-generated.py"; target=/runner.py ;;
  node-22-stdlib)
    image=$node_image
    executable=node; runner="$script_dir/check-generated.mjs"; target=/runner.mjs ;;
  *) echo 'Unsupported runtime' >&2; exit 2 ;;
esac
# The trusted operator may pull the fixed runtime image before customer code executes.
docker image inspect "$image" >/dev/null 2>&1 || docker pull "$image"
container=
cleanup() { [[ -z "$container" ]] || docker rm -f "$container" >/dev/null 2>&1 || true; }
trap cleanup EXIT
: > "$output/test.log"
begin=$SECONDS
result=0
restricted=(--network none --read-only --cap-drop ALL --security-opt no-new-privileges
  --pids-limit 64 --memory 256m --memory-swap 256m --cpus 1 --user "$(id -u):$(id -g)"
  --tmpfs /tmp:rw,nosuid,nodev,noexec,size=32m --mount "type=bind,src=$output,dst=/work,readonly" --workdir /work)
if [[ -d "$output/static" && -n "$(find "$output/static" -name '*.js' -type f -print -quit)" ]]; then
  docker image inspect "$node_image" >/dev/null 2>&1 || docker pull "$node_image"
  printf '%s\n' build > "$output/stage.txt"
  container=$(docker create "${restricted[@]}" \
    --mount "type=bind,src=$script_dir/check-browser-syntax.mjs,dst=/check-browser-syntax.mjs,readonly" \
    --entrypoint node "$node_image" --experimental-vm-modules /check-browser-syntax.mjs)
  set +e
  timeout 20s docker start -a "$container" 2>&1 | head -c 262144 >> "$output/test.log"
  result=${PIPESTATUS[0]}
  set -e
  cleanup
  container=
fi
for phase in build startup tests; do
  (( result == 0 )) || break
  printf '%s\n' "$phase" > "$output/stage.txt"
  remaining=$((120 - SECONDS + begin))
  (( remaining > 0 )) || { result=124; break; }
  container=$(docker create "${restricted[@]}" -e PYTHONDONTWRITEBYTECODE=1 \
    --mount "type=bind,src=$runner,dst=$target,readonly" \
    --mount "type=bind,src=$artifact_module,dst=/artifacts.py,readonly" \
    --entrypoint "$executable" "$image" "$target" "$phase")
  set +e
  timeout "${remaining}s" docker start -a "$container" 2>&1 | head -c 262144 >> "$output/test.log"
  result=${PIPESTATUS[0]}
  set -e
  docker rm -f "$container" >/dev/null
  container=
  (( result == 0 )) || break
done
printf '%s\n' "$result" > "$output/test-exit-code.txt"
cat "$output/test.log"
echo "Test exit code: $result; evidence: $output"
exit "$result"
