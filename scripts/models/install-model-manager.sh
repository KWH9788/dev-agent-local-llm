#!/usr/bin/env bash
# One-time operator setup on the trusted Linux Docker host.
set -euo pipefail
[[ $# == 1 ]] || { echo 'Usage: bash scripts/models/install-model-manager.sh PRIVATE_CONFIG_JSON' >&2; exit 2; }
cd "$(dirname "$0")/../.."
root=$PWD
config=$(realpath "$1")
[[ "$config" != "$root/"* && -f "$config" ]]
umask 077
mkdir -p "$HOME/.config/systemd/user"
python3 - "$root" "$config" "$HOME/.config/systemd/user/dev-agent-model-manager.service" <<'PY'
import json, stat, sys
from pathlib import Path
root, config, unit = map(Path, sys.argv[1:])
if stat.S_IMODE(config.stat().st_mode) & 0o077:
    raise SystemExit('The private manager config must have mode 600')
data = json.loads(config.read_text())
if len(data.get('token', '')) < 32:
    raise SystemExit('Generate a private token of at least 32 characters')
def quote(value):
    return '"' + str(value).replace('%', '%%').replace('\\', '\\\\').replace('"', '\\"') + '"'
unit.write_text('\n'.join([
    '[Unit]', 'Description=Local development agent model preparation',
    '[Service]', 'Type=simple',
    'Environment=' + quote('PYTHONPATH=' + str(root / 'src/backend')),
    'ExecStart=/usr/bin/python3 -m dev_agent.platform.models.model_manager --config ' + quote(config),
    'Restart=on-failure', 'RestartSec=5', 'NoNewPrivileges=true', 'UMask=0077',
    '[Install]', 'WantedBy=default.target', ''
]))
PY
systemd-analyze verify "$HOME/.config/systemd/user/dev-agent-model-manager.service"
# Keep the operator service running after SSH logout and at boot.
loginctl enable-linger "$(id -un)"
systemctl --user daemon-reload
systemctl --user enable --now dev-agent-model-manager.service
systemctl --user is-active dev-agent-model-manager.service
