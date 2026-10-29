#!/usr/bin/env bash
# Run generated tests in a restricted container. The output directory is preserved as evidence.
set -euo pipefail
[[ $# == 2 ]] || { echo 'Usage: bash scripts/run-generated.sh generation.json NEW_OUTPUT_DIRECTORY' >&2; exit 2; }
[[ $(id -u) != 0 ]] || { echo 'Run as a non-root user with Docker access' >&2; exit 2; }
umask 077
artifact=$(realpath "$1")
output=$(realpath -m "$2")
[[ -f "$artifact" && ! -e "$output" ]] || { echo 'Input must exist and output must be a new directory' >&2; exit 2; }
mkdir "$output"
chmod 700 "$output"
script_dir=$(cd "$(dirname "$0")" && pwd)
image='python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258'
docker run --rm -i --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  --user "$(id -u):$(id -g)" --mount "type=bind,src=$output,dst=/output" \
  --mount "type=bind,src=$script_dir/extract-generated.py,dst=/extract.py,readonly" \
  --entrypoint python "$image" /extract.py < "$artifact"
container=$(docker create --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  --pids-limit 64 --memory 256m --memory-swap 256m --cpus 1 --user "$(id -u):$(id -g)" \
  --tmpfs /tmp:rw,nosuid,nodev,noexec,size=32m -e PYTHONDONTWRITEBYTECODE=1 \
  --mount "type=bind,src=$output,dst=/work,readonly" \
  --mount "type=bind,src=$script_dir/check-generated.py,dst=/runner.py,readonly" --workdir /work \
  --entrypoint python "$image" /runner.py)
cleanup() { docker rm -f "$container" >/dev/null 2>&1 || true; }
trap cleanup EXIT
set +e
timeout 120s docker start -a "$container" 2>&1 | head -c 1048576 > "$output/test.log"
result=${PIPESTATUS[0]}
set -e
printf '%s\n' "$result" > "$output/test-exit-code.txt"
cat "$output/test.log"
echo "Test exit code: $result; evidence: $output"
exit "$result"
