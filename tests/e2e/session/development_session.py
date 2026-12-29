"""Exercise the development session lifecycle in a container without real host services."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time

source = Path(__file__).resolve().parents[3] / 'scripts/runtime/session/development-session.py'
with tempfile.TemporaryDirectory() as scratch:
    root = Path(scratch)
    scripts = root / 'scripts/runtime'
    session_dir = scripts / 'session'
    session_dir.mkdir(parents=True)
    shutil.copyfile(source, session_dir / source.name)
    (root / '.env').write_text('POSTGRES_PASSWORD=synthetic-only\n')
    binary = root / 'bin'
    binary.mkdir()
    docker = binary / 'docker'
    docker.write_text('#!/bin/sh\n[ "$COMPOSE_ENV_FILES" = "$TEST_ROOT/.env" ] || exit 9\necho "$@" >> "$TEST_ROOT/docker.log"\nexit "${DOCKER_EXIT:-0}"\n')
    docker.chmod(0o755)
    for name in ('execution', 'verification', 'preview'):
        worker_dir = scripts / name
        worker_dir.mkdir(parents=True, exist_ok=True)
        (worker_dir / f'{name}-worker.sh').write_text(
            f'#!/bin/sh\necho $$ > "$TEST_ROOT/{name}.pid"\n'
            '[ "$COMPOSE_ENV_FILES" = "$TEST_ROOT/.env" ] || exit 9\n'
            'trap "exit 0" TERM INT\nwhile true; do sleep 0.1; done\n')
    env = {**os.environ, 'PATH': str(binary) + ':' + os.environ['PATH'], 'TEST_ROOT': str(root)}
    command = ['python3', str(session_dir / source.name)]
    def wait_until(check):
        limit = time.monotonic() + 15
        while not check():
            assert time.monotonic() < limit, 'Development session did not reach its expected state'
            time.sleep(.1)
    with (root / 'output.log').open('w+') as log:
        process = subprocess.Popen(command, env=env, stdout=log, stderr=log)
        try:
            wait_until(lambda: all((root / f'{name}.pid').exists() for name in ('execution', 'verification', 'preview')))
            duplicate = subprocess.run(command, env=env, capture_output=True, timeout=10)
            assert duplicate.returncode != 0 and b'already running' in duplicate.stderr
            assert len((root / 'docker.log').read_text().splitlines()) == 1
            process.send_signal(signal.SIGTERM)
            assert process.wait(timeout=30) == 0
            for name in ('execution', 'verification', 'preview'):
                pid = int((root / f'{name}.pid').read_text())
                assert not Path(f'/proc/{pid}').exists(), 'Worker survived session termination'
            assert 'down' not in (root / 'docker.log').read_text()
            failed = subprocess.run(command, env={**env, 'DOCKER_EXIT':'7'}, capture_output=True, timeout=10)
            assert failed.returncode == 7
            for name in ('execution', 'verification', 'preview'):
                (root / f'{name}.pid').unlink()
            process = subprocess.Popen(command, env=env, stdout=log, stderr=log)
            wait_until(lambda: (root / 'verification.pid').exists())
            os.kill(int((root / 'verification.pid').read_text()), signal.SIGTERM)
            assert process.wait(timeout=30) != 0, 'A failed worker must not leave a seemingly ready session'
            other = int((root / 'execution.pid').read_text())
            assert not Path(f'/proc/{other}').exists()
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=30)
    # Verify optional external workspace override keeps lock files outside the repository checkout.
    external_ws = Path(tempfile.mkdtemp(prefix='external-session-ws-'))
    try:
        for name in ('execution', 'verification', 'preview'):
            (root / f'{name}.pid').unlink(missing_ok=True)
        env_ext = {**env, 'DEV_AGENT_WORKSPACE_ROOT': str(external_ws)}
        with (root / 'output-ext.log').open('w+') as log:
            process = subprocess.Popen(command, env=env_ext, stdout=log, stderr=log)
            try:
                wait_until(lambda: all((root / f'{name}.pid').exists() for name in ('execution', 'verification', 'preview')))
                assert (external_ws / '.development-session.lock').exists(), 'External workspace root did not receive lockfile'
                process.send_signal(signal.SIGTERM)
                assert process.wait(timeout=30) == 0
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=30)
    finally:
        shutil.rmtree(external_ws, ignore_errors=True)
    print('PASS: combined startup, duplicate refusal, startup failure, worker failure, stop and data-service preservation')
