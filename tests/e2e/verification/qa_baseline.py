"""Development controls only. Never pass this registry into the runner."""
from collections import Counter
from math import ceil
from statistics import median

# App, stage, normal control, scenario count, defect -> (scenario, causal steps, severe)
CONTROLS = [
    ("setup", "ui", "setup-checkpoints", 1, {
        "setup-export-stuck": (1, {6}, False),
        "setup-help-hidden": (1, {7, 11}, False),
    }),
    ("records", "crud", "storage-fixed", 5, {
        "storage-stale-view": (4, {10, 12}, True),
    }),
    ("location", "crud", "replacement-checkpoints", 1, {
        "replacement-stale-prefill": (1, {8}, False),
    }),
]


def rate(n, d):
    return {"count": n, "total": d, "rate": n / d if d else None}


def summarize(rows, controls):
    counts = Counter()
    reasons = Counter()
    durations = []
    for _, _, normal, size, defects in controls:
        counts["normal"] += size
        for name in [normal, *defects]:
            counts["attempts"] += 1
            counts["scenarios"] += size
            target, steps, severe = defects.get(name, (0, set(), False))
            counts["defects"] += int(bool(target))
            counts["severe"] += int(severe)
            row = rows.get(name, {})
            results = row.get("results", [])
            if not results:
                reasons[row.get("reason", "not_run")] += 1
                continue
            if sorted(r["id"] for r in results) != sorted(
                    f"REQ-001:{i}" for i in range(1, size + 1)):
                raise ValueError(f"scenario inventory changed: {name}")
            if row["plan"] != rows[normal]["plan"]:
                raise ValueError(f"unpaired plan: {name}")
            durations.append(row["seconds"])
            if any(r["incomplete_steps"] for r in results):
                reasons["incomplete"] += 1
            for result in results:
                counts["observed"] += int(not result["incomplete_steps"])
                if result["passed"]:
                    continue
                mismatch = set(result["mismatch_steps"]) - set(result["incomplete_steps"])
                if result["id"] == f"REQ-001:{target}" and mismatch & steps:
                    counts["hits"] += 1
                    counts["severe_hits"] += int(severe)
                elif not target and mismatch:
                    counts["false"] += 1
                else:
                    counts["unresolved"] += 1
    c = counts
    return dict(detection=rate(c["hits"], c["defects"]),
                severe=rate(c["severe_hits"], c["severe"]),
                false_positive=rate(c["false"], c["normal"]),
                false_share=rate(c["false"], c["false"] + c["hits"] + c["unresolved"]),
                coverage=rate(c["observed"], c["scenarios"]),
                unavailable=rate(sum(reasons.values()), c["attempts"]),
                reasons=dict(reasons), unresolved=c["unresolved"],
                seconds={"samples": len(durations), "median": median(durations) if durations else None,
                         "p95": sorted(durations)[ceil(.95 * len(durations))-1] if durations else None})


def report(rows):
    return dict(version=1, split="development", mode="fixed-plan", overall=summarize(rows, CONTROLS),
                apps={app[0]: summarize(rows, [app]) for app in CONTROLS},
                stages={stage: summarize(rows, [c for c in CONTROLS if c[1] == stage])
                        for stage in ("ui", "crud", "api", "combined")},
                repair=None, regression=None, gpu=None, model=None, attempts=rows)
