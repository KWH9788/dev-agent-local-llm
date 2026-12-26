#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."

export PREVIEW_DNS_ADDRESS=127.0.0.1
project="${COMPOSE_PROJECT_NAME:-preview-dns}-dns-$$"
container="$project-test"
compose=(docker compose -p "$project" -f config/compose/preview-dns.yaml)
trap '"${compose[@]}" down --remove-orphans' EXIT
"${compose[@]}" config --quiet
# Let Docker allocate loopback ports so the test works without host access to the container bridge.
"${compose[@]}" run -d --build --name "$container" \
    --publish 127.0.0.1::1053/udp --publish 127.0.0.1::1053/tcp dns
udp_address=$(docker port "$container" 1053/udp)
tcp_address=$(docker port "$container" 1053/tcp)
query=(dig @127.0.0.1 -p "${udp_address##*:}" +time=2 +tries=1)
first=preview-0123456789abcdef0123456789abcdef.test
second=preview-fedcba9876543210fedcba9876543210.test
for attempt in {1..10}; do
    if [[ $("${query[@]}" "$first" A +short) == "$PREVIEW_DNS_ADDRESS" ]]; then
        break
    fi
    sleep 1
done
[[ $("${query[@]}" "$first" A +short) == "$PREVIEW_DNS_ADDRESS" ]]
[[ $(dig @127.0.0.1 -p "${tcp_address##*:}" +time=2 +tries=1 "$second" A +tcp +short) == "$PREVIEW_DNS_ADDRESS" ]]
ipv6_response=$("${query[@]}" "$first" AAAA +noall +comments)
grep -F 'status: NOERROR' <<< "$ipv6_response"
grep -F 'ANSWER: 0' <<< "$ipv6_response"
"${query[@]}" ordinary.test A +noall +comments | grep -F 'status: NXDOMAIN'
"${query[@]}" example.org A +noall +comments | grep -F 'status: REFUSED'
