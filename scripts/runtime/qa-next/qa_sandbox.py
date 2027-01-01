"""Host-side provisioner. Each engine owns a fresh, loopback-only application."""

from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import uuid

from dev_agent.platform.shared.artifacts import RUNTIMES, application_files


_READY = """import socket,time
for _ in range(100):
    try:
        socket.create_connection(('127.0.0.1',8080),timeout=.2).close()
        break
    except OSError:
        time.sleep(.1)
else: raise SystemExit(1)
"""


def _docker(*args, data=None, timeout=40):
    return subprocess.run(["docker", *args], input=data, check=True, timeout=timeout,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout


def _start(stack, network, *args, browser=False):
    name = "qa-next-" + uuid.uuid4().hex
    memory = "2g" if browser else "256m"
    stack.callback(_docker, "rm", "-f", name, timeout=20)
    _docker("run", "-d", "--name", name, "--network", network, "--pull", "never",
            "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--user", "10001:10001", "--pids-limit", "256" if browser else "64",
            "--cpus", "2" if browser else "1", "--memory", memory, "--memory-swap", memory,
            "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=256m", "--log-driver", "none",
            "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "HOME=/tmp", *args)
    return name


def _result(value):
    if (not isinstance(value, dict) or value.get("status") not in ("held", "failed", "passed")
            or not isinstance(value.get("actual"), str)):
        raise ValueError("Invalid isolated QA response")
    return {k: value[k] for k in ("status", "actual", "png") if k in value}


def _send(process, value):
    process.stdin.write(json.dumps(value, allow_nan=False).encode() + b"\n")
    process.stdin.flush()


def _browser(process, step, infer):
    # Limit a single browser turn, preserving the page and cookies across turns.
    # Charge browser time separately from bounded backend inference and role switches.
    remaining = 360
    started = time.monotonic()
    deadline = threading.Timer(remaining, process.kill)
    deadline.start()
    try:
        _send(process, step)
        for _ in range(32):
            line = process.stdout.readline(16 * 1024 * 1024)
            if not line.endswith(b"\n"):
                raise ValueError("Incomplete browser response")
            reply = json.loads(line)
            if not isinstance(reply, dict) or "infer" not in reply:
                return _result(reply)
            if (reply["infer"] not in ("vision", "judge", "gen", "click")
                    or not isinstance(reply.get("payload"), dict)):
                raise ValueError("Unexpected inference request")
            deadline.cancel()
            remaining -= time.monotonic() - started
            if remaining <= 0:
                raise TimeoutError("Browser turn expired")
            result = infer(reply["infer"], reply["payload"])
            started = time.monotonic()
            deadline = threading.Timer(remaining, process.kill)
            deadline.start()
            _send(process, result)
        raise ValueError("Too many inference requests")
    finally:
        deadline.cancel()


def _close(process):
    process.kill()
    process.wait(timeout=10)
    process.stdout.close()
    process.stdin.close()


@contextmanager
def sandbox(files: dict[str, str], engine: str, *, infer=None):
    if engine not in ("browser", "api") or ("app.py" in files) == ("app.mjs" in files):
        raise ValueError("Unknown engine or ambiguous app entrypoint")
    runtime = "python-3.12-stdlib" if "app.py" in files else "node-22-stdlib"
    spec = RUNTIMES[runtime]
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        # The outer temporary directory stays private. Only this inner directory
        # is exposed read-only to the unprivileged application process.
        directory = Path(tmp) / "app"
        directory.mkdir()
        directory.chmod(0o755)
        for name, content in application_files(files, runtime).items():
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            for parent in path.parents:
                if parent == directory:
                    break
                parent.chmod(0o755)
            path.write_bytes(content.encode("utf-8"))
            path.chmod(0o444)
        executable, entry = spec["run_command"]
        app = _start(stack, "none", "--mount", f"type=bind,src={directory},dst=/app,readonly",
                     "--workdir", "/app", "--entrypoint", executable, spec["image"], entry)
        browser = engine == "browser"
        image = (os.environ.get("QA_NEXT_BROWSER_IMAGE", "qa-next-browser:local") if browser
                 else os.environ.get("QA_NEXT_HURL_IMAGE", "qa-next-hurl:local"))
        worker = _start(stack, f"container:{app}", "--entrypoint", "python", image,
                        "-c", "import time; time.sleep(86400)", browser=browser)
        _docker("exec", worker, "python", "-c", _READY)
        cmd = ["exec", "-i", worker, "python", "-u", "-m"]
        if browser:
            process = subprocess.Popen(
                ["docker", *cmd, "dev_agent.engines.qa.next.browser"], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
            stack.callback(_close, process)

        def execute(step):
            if step.get("engine") != engine:
                raise ValueError("Engine mismatch")
            if browser:
                return _browser(process, step, infer)
            response = _docker(*cmd, "dev_agent.engines.qa.next.http_checks",
                               data=json.dumps(step, allow_nan=False).encode(), timeout=40)
            return _result(json.loads(response))

        yield execute
