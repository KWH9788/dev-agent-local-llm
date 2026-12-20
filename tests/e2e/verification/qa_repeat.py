"""Compare two fixed-plan runs on the same development apps."""
import json
from contextlib import contextmanager
import subprocess
from threading import Event, Thread
from time import monotonic
from pathlib import Path
from random import Random
from statistics import mean, stdev
import sys

from qa_baseline import CONTROLS, report


@contextmanager
def resources(row):
    """Sample the whole runner. GB10 reports unified memory through Linux."""
    if row is None:
        yield
        return
    stop = Event()
    start = monotonic()
    series = row["host_samples"] = []

    def collect():
        while not stop.is_set():
            sample = dict(offset=round(monotonic() - start, 3), used_kib=None, gpu_pct=None)
            try:
                mem = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
                sample["used_kib"] = int(mem["MemTotal"].split()[0]) - int(mem["MemAvailable"].split()[0])
            except (KeyError, OSError, ValueError):
                pass
            try:
                sample["gpu_pct"] = int(subprocess.check_output(
                    ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                    timeout=2, stderr=subprocess.DEVNULL))
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            series.append(sample)
            stop.wait(1)

    thread = Thread(target=collect)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        row["peak_host_kib"] = max((s["used_kib"] for s in series if s["used_kib"] is not None), default=None)


def paired(values):
    if not values:
        return {"apps": 0, "mean": None, "interval95": None}
    interval = None
    if len(values) > 1:
        rng = Random(0)
        samples = sorted(mean(rng.choices(values, k=len(values))) for _ in range(4000))
        interval = [samples[99], samples[3899]]
    return {"apps": len(values), "mean": mean(values), "interval95": interval}


def compare(first, second):
    for key in ("version", "split", "mode", "browser", "viewport", "timeout_seconds",
                "retries", "revision"):
        if first[key] != second[key]:
            raise ValueError(f"changed experiment: {key}")
    a, b = first["attempts"], second["attempts"]
    before, after = report(a), report(b)
    changes, regressions, times = {}, [], {}
    for app, _, normal, _, defects in CONTROLS:
        old, new = before["apps"][app], after["apps"][app]
        changes[app] = {}
        for metric in ("detection", "severe", "coverage", "false_positive", "unavailable"):
            x, y = old[metric]["rate"], new[metric]["rate"]
            changes[app][metric] = None if None in (x, y) else y - x
        for name in [normal, *defects]:
            left, right = a[name], b[name]
            if left["plan"] != right["plan"] or left["files"] != right["files"]:
                raise ValueError(f"changed inputs: {name}")
            results = {r["id"]: r for r in right.get("results", [])}
            for r in left.get("results", []):
                current = results.get(r["id"])
                if r["passed"] and not r["incomplete_steps"] and (
                        not current or not current["passed"] or current["incomplete_steps"]):
                    regressions.append([name, r["id"]])
            if left.get("results") and right.get("results"):
                x, y = left["seconds"], right["seconds"]
                times[name] = {"delta": y - x, "sample_sd": stdev([x, y])}
            else:
                times[name] = None
        changes[app]["median_seconds"] = (
            new["seconds"]["median"] - old["seconds"]["median"]
            if all(times[n] for n in [normal, *defects]) else None)
    summary = {key: paired([v[key] for v in changes.values() if v[key] is not None])
               for key in next(iter(changes.values()))}
    return dict(app_deltas=changes, paired=summary, regressions=regressions, seconds=times)


if __name__ == "__main__":
    print("QA_REPEAT_V1", json.dumps(compare(*(json.loads(Path(p).read_text()) for p in sys.argv[1:]))))
