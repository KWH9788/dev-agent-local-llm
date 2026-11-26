"""Verify the generated unit with real systemd parsing, without installing a service."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

with tempfile.TemporaryDirectory(prefix='model-manager-install-test-') as scratch:
    root = Path(scratch)
    home = root / 'home with spaces'
    home.mkdir()
    binary = root / 'bin'
    binary.mkdir()
    for name in ('loginctl', 'systemctl'):
        tool = binary / name
        tool.write_text('#!/bin/sh\nexit 0\n')
        tool.chmod(0o755)
    config = root / 'private config.json'
    token = 'synthetic-private-token-' + 'x' * 32
    config.write_text(json.dumps({'token': token}))
    config.chmod(0o600)
    environment = {**os.environ, 'HOME': str(home), 'PATH': str(binary) + ':' + os.environ['PATH']}
    subprocess.run(['bash', 'scripts/models/install-model-manager.sh', str(config)], env=environment, check=True)
    unit = home / '.config/systemd/user/dev-agent-model-manager.service'
    text = unit.read_text()
    assert token not in text
    assert 'Restart=on-failure' in text
    assert 'NoNewPrivileges=true' in text
    subprocess.run(['systemd-analyze', 'verify', str(unit)], check=True)
    # Reproduce the rejected scalar-path quoting from the first real installation.
    invalid = root / 'invalid-working-directory.service'
    invalid.write_text(text.replace('[Service]\n', '[Service]\nWorkingDirectory="/synthetic/path"\n'))
    rejected = subprocess.run(['systemd-analyze', 'verify', str(invalid)], capture_output=True)
    assert rejected.returncode != 0
    print('PASS: generated user service accepted by systemd, quoted scalar-path regression rejected, no real service or linger change')
