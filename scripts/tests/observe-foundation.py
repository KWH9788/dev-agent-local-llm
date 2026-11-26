"""Run inside a container; keep 24-hour probe evidence in a mounted directory."""
import json
import os
import time
import urllib.request
from pathlib import Path

directory = Path("/evidence")
directory.mkdir(exist_ok=True)
events = directory / "observations.jsonl"
summary = directory / "summary.json"
duration = int(os.environ.get("OBSERVATION_SECONDS", "86400"))
interval = int(os.environ.get("OBSERVATION_INTERVAL", "60"))
if duration < 1 or interval < 1:
    raise ValueError("Observation duration and interval must be positive")
previous = []
if events.exists():
    previous = [json.loads(line) for line in events.read_text().splitlines() if line.strip()]
started = previous[0]["timestamp"] if previous else time.time()
failures = sum(not event["ok"] for event in previous)
count = len(previous)
last = previous[-1]["timestamp"] if previous else None
while True:
    now = time.time()
    ok = True
    error = None
    try:
        with urllib.request.urlopen("http://frontend/api/health/ready", timeout=10) as response:
            result = json.load(response)
            ok = result.get("status") == "ok" and result.get("database") == "ok"
    except Exception as exception:
        ok = False
        error = type(exception).__name__
    gap = last is not None and now - last > interval * 2 + 10
    ok = ok and not gap
    elapsed = now - started
    count += 1
    failures += not ok
    event = {"timestamp": now, "ok": ok, "gap": gap, "error": error}
    with events.open("a") as stream:
        stream.write(json.dumps(event) + "\n")
    report = {
        "started_at": started, "last_checked_at": now, "elapsed_seconds": elapsed,
        "required_seconds": duration, "samples": count, "failures": failures,
        "status": "running" if elapsed < duration else ("passed" if failures == 0 else "failed"),
    }
    temporary = directory / "summary.tmp"
    temporary.write_text(json.dumps(report, indent=2) + "\n")
    temporary.replace(summary)
    print(json.dumps(report), flush=True)
    if elapsed >= duration:
        break
    last = now
    time.sleep(min(interval, duration - elapsed))
