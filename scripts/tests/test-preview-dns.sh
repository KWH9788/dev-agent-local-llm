#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

export PREVIEW_DNS_ADDRESS=127.0.0.1
project="${COMPOSE_PROJECT_NAME:-preview-dns}-dns-$$"
container="$project-test"
compose=(docker compose -p "$project" -f infra/compose/preview-dns.yaml)
trap '"${compose[@]}" down --remove-orphans' EXIT
"${compose[@]}" config --quiet
# Query the bridge directly so concurrent tests never claim the host DNS port.
"${compose[@]}" run -d --build --name "$container" dns
address=$(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$container")
query=(dig "@$address" -p 1053 +time=2 +tries=1)
first=preview-0123456789abcdef0123456789abcdef.test
second=preview-fedcba9876543210fedcba9876543210.test
for attempt in {1..10}; do
    if [[ $("${query[@]}" "$first" A +short) == "$PREVIEW_DNS_ADDRESS" ]]; then
        break
    fi
    sleep 1
done
[[ $("${query[@]}" "$first" A +short) == "$PREVIEW_DNS_ADDRESS" ]]
[[ $("${query[@]}" "$second" A +tcp +short) == "$PREVIEW_DNS_ADDRESS" ]]
"${query[@]}" "$first" AAAA +noall +comments | grep -E 'status: NOERROR'
"${query[@]}" "$first" AAAA +noall +comments | grep -E 'ANSWER: 0'
"${query[@]}" ordinary.test A +noall +comments | grep -F 'status: NXDOMAIN'
"${query[@]}" example.org A +noall +comments | grep -F 'status: REFUSED'
