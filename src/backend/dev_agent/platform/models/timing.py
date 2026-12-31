"""Optional single-session timings shared by API and worker processes inside the backend container."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys
import time

EVENTS = Path("/tmp/dev-agent-model-times.jsonl")


@contextmanager
def measure(phase, role):
    if not EVENTS.exists():
        yield
        return
    started = time.monotonic_ns()
    success = False
    try:
        yield
        success = True
    finally:
        row = dict(phase=phase, role=role, success=success,
                   duration_ms=round((time.monotonic_ns() - started) / 1_000_000, 3))
        try:
            fd = os.open(EVENTS, os.O_WRONLY | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(json.dumps(row) + "\n")
        except OSError:
            # Optional observations must not change the model outcome.
            print("Model timing observation unavailable", file=sys.stderr)


if __name__ == "__main__":
    if sys.argv[1:] == ["start"]:
        EVENTS.touch(mode=0o600, exist_ok=False)
    elif sys.argv[1:] == ["finish"] and not EVENTS.is_symlink():
        print(EVENTS.read_text(encoding="utf-8"), end="")
        EVENTS.unlink()
    else:
        raise SystemExit("Expected start or finish")
