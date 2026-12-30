"""Start the app and its trusted host workers as one local development session."""
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import time


def main():
    root = Path(__file__).resolve().parents[3]
    os.chdir(root)
    os.umask(0o077)
    # Compose files live below the checkout; all child workers need the root settings.
    environment_file = root / ".env"
    if environment_file.is_file() and "COMPOSE_ENV_FILES" not in os.environ:
        os.environ["COMPOSE_ENV_FILES"] = str(environment_file)
    workspace_env = os.environ.get('DEV_AGENT_WORKSPACE_ROOT', '').strip()
    workspace = Path(workspace_env).expanduser().resolve() if workspace_env else (root / 'workspace')
    workspace.mkdir(parents=True, exist_ok=True)
    with (workspace / '.development-session.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('A development session is already running in this checkout.') from None
        children = []
        stopping = False

        def stop(signum, frame):
            nonlocal stopping
            stopping = True

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        try:
            app = subprocess.Popen(['docker', 'compose', '-f', 'config/compose/compose.yaml',
                                    'up', '-d', '--build', '--wait', '--wait-timeout', '180'],
                                   start_new_session=True)
            children.append(app)
            while app.poll() is None and not stopping:
                time.sleep(.2)
            if stopping:
                return 0
            if app.returncode:
                return app.returncode
            for name in ('execution', 'verification', 'preview'):
                children.append(subprocess.Popen(
                    ['bash', f'scripts/runtime/{name}/{name}-worker.sh', str(workspace / name)],
                    start_new_session=True))
            print('Development session ready: app, execution and verification workers started. '
                  'Keep this session running while using the web app. Ctrl+C stops workers; data is preserved.',
                  flush=True)
            while not stopping:
                for child in children[1:]:
                    if child.poll() is not None:
                        print('A development worker stopped. Inspect the output above and restart the session.',
                              flush=True)
                        return child.returncode or 1
                time.sleep(.5)
            return 0
        finally:
            # Signal whole worker groups so an in-flight task cannot be left detached.
            for child in children:
                if child.poll() is None:
                    try:
                        os.killpg(child.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
            deadline = time.monotonic() + 25
            for child in children:
                try:
                    child.wait(timeout=max(.1, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    child.wait()
            # Compose services stay available; never stop or remove the database here.


if __name__ == '__main__':
    raise SystemExit(main())
