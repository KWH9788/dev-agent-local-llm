"""Compile, start and test generated Python code inside its restricted container."""
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

if os.geteuid() == 0:
    raise SystemExit("Generated code must run as a non-root user")
phase = sys.argv[1]
if phase == "build":
    for name in ("app.py", "test_app.py"):
        compile(Path(name).read_text(encoding="utf-8"), name, "exec")
    try:
        subprocess.run([sys.executable, "-c", "import app"], timeout=4, check=True)
    except subprocess.TimeoutExpired:
        raise SystemExit("Application import must return without starting its server") from None
    print("PASS: Python source compiles and app imports", flush=True)
elif phase == "startup":
    process = subprocess.Popen([sys.executable, "-u", "app.py"], start_new_session=True)
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise SystemExit(f"Application exited during startup: {process.returncode}")
            try:
                with socket.create_connection(("127.0.0.1", 8080), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.2)
        else:
            raise SystemExit("Application did not listen on 127.0.0.1:8080 within 20 seconds")
        print("PASS: application started on 127.0.0.1:8080", flush=True)
    finally:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
elif phase == "tests":
    import unittest
    sys.path.insert(0, "/work")
    suite = unittest.defaultTestLoader.discover("/work", pattern="test_app.py")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.testsRun > len(result.skipped) and result.wasSuccessful() else 1)
else:
    raise SystemExit("Unknown execution phase")
