#!/usr/bin/env bash
# The private channel belongs to one trusted worker; standalone calls retain the CLI.
set -euo pipefail
role=$1
shift
case "$role" in execution|verification|delivery) ;; *) exit 2 ;; esac
compose=(docker compose -f infra/compose/compose.yaml)
bridge=dev_agent.shared.worker_command
# Metadata commands never consume the developer terminal or a parent worker pipe.
case "$role:${1:-}" in
  execution:progress|execution:finish|verification:prepare-ui|verification:execution-result|verification:finish|delivery:*) ;;
  *) exec </dev/null ;;
esac
if [[ ${1:-} == --start ]]; then
  channel=$2
  "${compose[@]}" exec -d -T --interactive=false backend python -m "$bridge" serve "$role" "$channel"
  # A detached exec returns before Python has imported the domain modules.
  for attempt in $(seq 1 50); do
    if "${compose[@]}" exec -T backend python -c 'import os,sys; from dev_agent.shared.worker_command import address; sys.exit(not os.path.exists(address(*sys.argv[1:])))' "$role" "$channel"; then exit 0; fi
    sleep .1
  done
  echo 'Worker command session did not start' >&2
  exit 1
elif [[ ${1:-} == --stop ]]; then
  exec "${compose[@]}" exec -T backend python -m "$bridge" client "$role" "$2" --stop </dev/null
elif [[ "$role:$1" == verification:hold || "$role:$1" == verification:hold-queued || "$role:$1" == execution:finish || "$role:$1" == delivery:failed ]]; then
  # Cancellation/finalization must not queue behind an interrupted long command.
  exec "${compose[@]}" exec -T backend python -m "dev_agent.features.$role.service" "$@"
elif [[ -n ${DEV_AGENT_COMMAND_CHANNEL:-} ]]; then
  exec "${compose[@]}" exec -T backend python -m "$bridge" client "$role" "$DEV_AGENT_COMMAND_CHANNEL" "$@"
else
  exec "${compose[@]}" exec -T backend python -m "dev_agent.features.$role.service" "$@"
fi
