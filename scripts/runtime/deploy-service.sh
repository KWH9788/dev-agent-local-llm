#!/usr/bin/env bash
# Run in the authorized service clone, after the exact target has passed PR checks.
set -euo pipefail
[[ $# == 2 && $1 =~ ^[0-9a-f]{40}$ ]] || { echo 'Usage: bash scripts/runtime/deploy-service.sh MAIN_SHA NEW_PRIVATE_EVIDENCE_DIRECTORY' >&2; exit 2; }
cd "$(git rev-parse --show-toplevel)"
[[ $(git branch --show-current) == main && -z $(git status --porcelain) ]] || { echo 'Deployment requires a clean main clone'; exit 2; }
target=$1
output=$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve())' "$2")
[[ "$output" != "$PWD" && "$output" != "$PWD/"* && ! -e "$output" ]] || { echo 'Use a new evidence directory'; exit 2; }
umask 077
mkdir -p "$output"
chmod 700 "$output"
exec 9>"$(git rev-parse --git-path deployment.lock)"
flock -n 9 || { echo 'Another deployment holds the lock'; exit 2; }
git fetch origin main
[[ $(git rev-parse origin/main) == "$target" ]] || { echo 'Target must be the current origin/main'; exit 2; }
git merge-base --is-ancestor HEAD "$target"
[[ -f .env ]] || { echo 'The existing service .env is required'; exit 2; }
compose=(docker compose --env-file .env -f config/compose/compose.yaml)
"${compose[@]}" config --quiet
old=$(git rev-parse HEAD)
printf '%s\n' "$old" > "$output/previous-revision.txt"
cp .env "$output/environment.backup"
for service in backend frontend; do
    container=$("${compose[@]}" ps -q "$service")
    [[ -n "$container" ]]
    docker inspect --format '{{.Image}}' "$container" > "$output/$service.image"
    docker image tag "$(cat "$output/$service.image")" "dev-agent-rollback-$service:$old"
done
assert_idle() {
    for table in interview_turn requirement_draft code_generation execution_run verification_session qa_next_run; do
        exists=$("${compose[@]}" exec -T db psql -U dev_agent -d dev_agent -At -v ON_ERROR_STOP=1 -c "SELECT to_regclass('public.$table') IS NOT NULL")
        [[ "$exists" == t ]] || continue
        active=$("${compose[@]}" exec -T db psql -U dev_agent -d dev_agent -At -v ON_ERROR_STOP=1 -c "SELECT count(*) FROM $table WHERE status IN ('pending','queued','running','repair_queued','repairing','paused')")
        [[ "$active" == 0 ]] || { echo "Active work in $table; deployment stopped" >&2; exit 1; }
    done
}
assert_idle
db=$("${compose[@]}" ps -q db)
[[ -n "$db" ]]
printf '%s\n' "$db" > "$output/database-container.txt"
docker inspect --format '{{range .Mounts}}{{if eq .Type "volume"}}{{.Name}}{{end}}{{end}}' "$db" > "$output/database-volume.txt"
"${compose[@]}" exec -T db pg_dump -U dev_agent -d dev_agent -Fc > "$output/database.dump"
[[ -s "$output/database.dump" ]]
"${compose[@]}" exec -T db pg_restore --list < "$output/database.dump" > "$output/database-contents.txt"
sha256sum "$output/database.dump" > "$output/database.sha256"
for table in interview_project interview_turn requirement_draft requirement_approval code_generation generated_check qa_next_run qa_next_image qa_next_budget; do
    exists=$("${compose[@]}" exec -T db psql -U dev_agent -d dev_agent -At -v ON_ERROR_STOP=1 -c "SELECT to_regclass('public.$table') IS NOT NULL")
    [[ "$exists" != t ]] || printf '%s\n' "$table" >> "$output/existing-tables.txt"
done
snapshot() {
    while IFS= read -r table; do
        "${compose[@]}" exec -T db psql -U dev_agent -d dev_agent -At -v ON_ERROR_STOP=1 -c \
            "SELECT '$table',count(*),md5(COALESCE(string_agg(md5(row_to_json(t)::text),'' ORDER BY md5(row_to_json(t)::text)),'')) FROM $table t"
    done < "$output/existing-tables.txt"
}
snapshot > "$output/data-before.txt"
git merge --ff-only "$target"
export APP_REVISION=$target
python3 - <<'PYENV'
import os
from pathlib import Path
path = Path('.env')
lines = [line for line in path.read_text().splitlines() if not line.startswith('APP_REVISION=')]
path.write_text('\n'.join(lines + ['APP_REVISION=' + os.environ['APP_REVISION']]) + '\n')
PYENV
"${compose[@]}" build backend frontend > "$output/build.log" 2>&1
assert_idle
# Only the application services are recreated. Never remove the database volume.
"${compose[@]}" up -d --no-deps --wait --wait-timeout 180 backend frontend > "$output/start.log" 2>&1
[[ $("${compose[@]}" ps -q db) == "$db" ]]
"${compose[@]}" exec -T -e EXPECTED_REVISION="$target" backend python - <<'PY' > "$output/verification.json"
import json, os, urllib.request
with urllib.request.urlopen('http://frontend/api/status', timeout=10) as response:
    status = json.load(response)
with urllib.request.urlopen('http://frontend/revision.txt', timeout=10) as response:
    frontend = response.read().decode().strip()
assert status['api']['revision'] == frontend == os.environ['EXPECTED_REVISION']
assert status['api']['status'] == status['database']['status'] == 'ok'
print(json.dumps({'revision': frontend, 'status': status}, ensure_ascii=False))
PY
snapshot > "$output/data-after.txt"
if ! cmp -s "$output/data-before.txt" "$output/data-after.txt"; then
    echo 'Existing application data changed; review private snapshots and concurrent writes before declaring success' >&2
    exit 1
fi
printf '%s\n' "$target" > "$output/deployed-revision.txt"
printf 'Verified application deployment: %s\nEvidence: %s\n' "$target" "$output"
