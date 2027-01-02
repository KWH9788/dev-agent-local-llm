#!/usr/bin/env python3
"""Automated EVAL-001 benchmark runner for local LLM instances.

Drives a running dev-agent-local-llm instance through natural-language interview,
requirement approval, code generation, and independent QA verification using only
natural-language briefs (never injecting test code or HTTP specs).
"""

from __future__ import annotations

import argparse
import hashlib
import zipfile
import datetime as dt
import json
import os
import pathlib
import subprocess
import sys
import urllib.parse
import tempfile
import time
import urllib.error
import urllib.request
from uuid import uuid4

QA_NEXT_TERMINAL = {"passed", "failed", "held", "stopped"}
LEGACY_QA_TERMINAL = {"passed", "held"}
GENERATION_TERMINAL = {"completed", "failed"}
DRAFT_TERMINAL = {"completed", "failed"}


class ApiError(RuntimeError):
    def __init__(self, status: int, detail: str):
        super().__init__(f"HTTP {status}: {detail}")
        self.status = status
        self.detail = detail


class Client:
    def __init__(self, base_url: str, timeout: float = 120.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def request(self, method: str, path: str, body: dict | None = None, timeout: float | None = None) -> dict | list:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {"Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw)
                detail = parsed.get("detail", raw) if isinstance(parsed, dict) else raw
            except json.JSONDecodeError:
                detail = raw
            raise ApiError(exc.code, str(detail)) from None


def load_cases(
    cases_path: pathlib.Path,
    *,
    stages: set[int] | None = None,
    split: str = "all",
    case_ids: set[str] | None = None,
) -> list[dict]:
    data = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = data.get("cases", [])
    selected: list[dict] = []
    for item in cases:
        if stages and item["stage"] not in stages:
            continue
        if split != "all" and item["split"] != split:
            continue
        if case_ids and item["id"] not in case_ids:
            continue
        selected.append(item)
    return selected


def poll_until(fetch, is_done, *, poll_interval: float, timeout_seconds: float, label: str) -> dict:
    deadline = time.monotonic() + timeout_seconds
    last = fetch()
    while not is_done(last):
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Timed out waiting for {label} (last status: {last.get('status')})")
        time.sleep(poll_interval)
        last = fetch()
    return last


def capture_environment(client: Client) -> dict:
    status = client.request("GET", "/api/status", timeout=15.0)
    runtime = client.request("GET", "/api/model-runtime", timeout=15.0)
    cfg = client.request("GET", "/api/qa-next/runs/config", timeout=15.0)
    api = status.get("api", {})
    if api.get("status") != "ok" or not api.get("revision") or status.get("database", {}).get("status") != "ok":
        raise ValueError("Check /api/status and restore the API and database before running cases.")
    if runtime.get("mode") != "direct" and not (
        runtime.get("mode") == "automatic" and runtime.get("status") in {"ready", "idle"}
    ):
        raise ValueError("Model manager is not ready. Check /api/model-runtime before starting.")
    if type(cfg.get("active")) is not bool:
        raise ValueError("Cannot identify the QA mode. Check /api/qa-next/runs/config.")
    return dict(base_url=client.base_url, api_revision=api["revision"], document_model=status.get("document_model"),
                model_runtime=runtime, qa_next_active=cfg["active"])


def validate_host_config(env):
    for key in ("MODEL_MANAGER", "DOCUMENT_MODEL", "CODE_MODEL", "VERIFICATION_MODEL", "QA_VISION_MODEL"):
        url = env.get(key + "_URL", "")
        if not url and key in {"VERIFICATION_MODEL", "QA_VISION_MODEL"}:
            continue
        parsed = urllib.parse.urlsplit(url.rstrip("/"))
        if (parsed.scheme not in ("http", "https") or not parsed.port or parsed.path != "/v1"
                or parsed.query or parsed.fragment or parsed.username or parsed.password
                or parsed.hostname != env.get(key + "_ALLOWED_IP")):
            raise ValueError(f"Check {key}_URL: use the configured local IP, port and /v1.")
    if len(env.get("MODEL_MANAGER_TOKEN", "")) < 32:
        raise ValueError("Set the private model manager token in .env.")


def host_preflight(root):
    compose = ["docker", "compose", "--env-file", str(root / ".env"), "-f", str(root / "config/compose/compose.yaml")]
    config = json.loads(subprocess.check_output([*compose, "config", "--format", "json"]))
    backend = config["services"]["backend"]
    validate_host_config(backend["environment"])
    if str(backend["environment"].get("QA_NEXT_ACTIVE")) != "1":
        raise ValueError("Enable QA_NEXT_ACTIVE=1 for a DGX baseline.")
    for tool in ("Browser", "Hurl"):
        recipe = root / f"config/qa/Next{tool}.Dockerfile"
        for line in recipe.read_text(encoding="utf-8").splitlines():
            if not line.startswith("COPY src/backend/"):
                continue
            for name in line.split()[1:-1]:
                src = root / name
                for path in [src, *src.rglob("*")]:
                    bits = 0o005 if path.is_dir() else 0o004
                    if path.stat().st_mode & bits != bits:
                        raise ValueError(f"{path} unreadable by QA image user. Restore source archive modes; keep .env private.")
        image = os.getenv(f"QA_NEXT_{tool.upper()}_IMAGE", f"qa-next-{tool.lower()}:local")
        if subprocess.run(["docker", "image", "inspect", image], stdout=subprocess.DEVNULL).returncode:
            raise ValueError(f"Build {image} with {recipe} before starting the development workers.")
    return compose, backend["build"]["args"]["APP_REVISION"]


def preview_results(observations):
    verdicts = {}
    for row in observations:
        key = row["id"]
        if not key or key in verdicts:
            raise ValueError("Assign a unique ID to each independent preview check.")
        if row.get("action_performed") is False:
            verdicts[key] = "blocked"
        elif row.get("action_performed") is not True or row.get("observed") is None or row.get("expected") is None:
            verdicts[key] = "unverified"
        else:
            verdicts[key] = "passed" if row["observed"] == row["expected"] else "failed"
    return verdicts


def check_approval(draft, approval):
    if not isinstance(approval, dict) or type(approval.get("version")) is not int or (
        approval.get("document_id") != draft["id"] or approval.get("version") != draft["version"]
    ):
        raise ValueError("Approval does not match the submitted document and version; stop generation.")


def repair_count(qa, next_active):
    repairs = qa.get("repairs")
    if next_active and type(repairs) is int and repairs >= 0:
        return repairs
    if not next_active and isinstance(repairs, list):
        return len(repairs)
    raise ValueError("Invalid repairs field; check the QA API version before comparing results.")


MILESTONES = ("interviewed", "drafted", "approved", "generated", "qa_requested", "qa_steps", "passed")


def blocker(row, steps):
    """Keep the earliest observed blocker separate from the final repair outcome."""
    for step in steps:
        if step["status"] in ("held", "failed"):
            actual = str(step.get("actual"))
            if "unsupported predicate" in actual:
                return "predicate"
            if "ambiguous" in actual:
                return "control"
            return "browser_" + step["status"]
    reason = row.get("reason") or ""
    for marker, category in (("수정", "repair"), ("QA 계획", "plan"), ("승인하세요", "draft")):
        if marker in reason:
            return category
    return row.get("outcome", "unknown")


def replay_blockers(report, traces):
    by_id = {trace["id"]: trace["steps"] for trace in traces}
    return [{"id": row["id"], "first_observed": blocker(row, by_id.get(row["id"], [])),
             "terminal": row.get("reason"), "milestones": sorted(reached(row))}
            for row in report["results"]]


def reached(row):
    # v1 reports have no intermediate event log. Infer only what the terminal outcome proves.
    outcome = row["outcome"]
    if "milestones" in row:
        steps = set(row["milestones"])
    elif outcome.startswith("qa_"):
        steps = set(MILESTONES[:5])
    else:
        count = {"draft_failed": 1, "blocked_open_questions": 2, "generation_failed": 3}.get(outcome, 0)
        steps = set(MILESTONES[:count])
    if outcome == "qa_passed":
        steps.update(("passed", "qa_steps"))
    return steps


def validate_cohort(current, previous):
    def index(rows):
        by_id = {r["id"]: (r["stage"], r["split"]) for r in rows}
        if not rows or len(by_id) != len(rows):
            raise ValueError("Expected one result per case; remove duplicate IDs and retry.")
        return by_id

    a, b = index(current), index(previous)
    if a != b:
        raise ValueError(f"Use identical IDs, stages and splits. Missing: {sorted(b.keys()-a.keys())}; "
                         f"extra: {sorted(a.keys()-b.keys())}; changed: {sorted(k for k in a.keys() & b.keys() if a[k]!=b[k])}")


def case_record(case, qa_next_active):
    return {
        "id": case["id"],
        "stage": case["stage"],
        "stage_name": case["stage_name"],
        "split": case["split"],
        "title": case["title"],
        "requires_browser_storage": case.get("requires_browser_storage", False),
        "requires_external_network": case.get("requires_external_network", False),
        "outcome": "error",
        "project_id": None,
        "document_id": None,
        "document_version": None,
        "generation_id": None,
        "generation_model": None,
        "qa_run_id": None,
        "qa_mode": "qa-next" if qa_next_active else "legacy",
        "repair_attempts": 0,
        "approved_scenarios": 0,
        "draft_scenarios": 0,
        "milestones": [],
        "approval": None,
        "stage_latencies_ms": {},
        "reason": "",
        "total_duration_ms": 0,
    }


def run_case(
    client: Client,
    case: dict,
    *,
    qa_next_active: bool,
    poll_interval: float,
    stage_timeout: float,
) -> dict:
    started = time.monotonic()
    record = case_record(case, qa_next_active)

    try:
        # 1. Create isolated project
        t0 = time.monotonic()
        project = client.request(
            "POST",
            "/api/projects",
            {"request_id": str(uuid4()), "title": f"[EVAL-001] {case['id']} {case['title']}"},
        )
        project_id = project["id"]
        record["project_id"] = project_id

        # 2. Natural-language interview turn
        turn = client.request(
            "POST",
            f"/api/projects/{project_id}/interview/turns",
            {"request_id": str(uuid4()), "content": case["brief"]},
            timeout=stage_timeout,
        )
        record["stage_latencies_ms"]["interview"] = int((time.monotonic() - t0) * 1000)
        if turn.get("status") != "completed":
            record["outcome"] = "interview_failed"
            record["reason"] = str(turn.get("error") or turn.get("status"))
            return record

        # 3. Draft requirement specification (+ 1 natural-language clarification if open_questions remain)
        record["milestones"].append("interviewed")
        t1 = time.monotonic()
        draft, review = _generate_and_review_draft(
            client, project_id, poll_interval=poll_interval, timeout=stage_timeout
        )
        if (
            draft.get("status") == "completed"
            and not review.get("can_approve")
            and case.get("clarification")
        ):
            clar_turn = client.request(
                "POST",
                f"/api/projects/{project_id}/interview/turns",
                {"request_id": str(uuid4()), "content": case["clarification"]},
                timeout=stage_timeout,
            )
            if clar_turn.get("status") == "completed":
                draft, review = _generate_and_review_draft(
                    client, project_id, poll_interval=poll_interval, timeout=stage_timeout
                )
        record["stage_latencies_ms"]["specification"] = int((time.monotonic() - t1) * 1000)
        record["document_id"] = draft.get("id")
        record["document_version"] = draft.get("version")

        if draft.get("status") != "completed":
            record["outcome"] = "draft_failed"
            record["reason"] = str(draft.get("error") or draft.get("status"))
            return record

        reqs = ((draft.get("content") or {}).get("requirements")) or []
        record["milestones"].append("drafted")
        record["draft_scenarios"] = sum(len(r.get("scenarios") or []) for r in reqs)

        if not review.get("can_approve"):
            record["outcome"] = "blocked_open_questions"
            record["reason"] = "; ".join(review.get("blockers") or ["approval blocked"])
            return record

        # 4. Approve exact immutable version
        approval = client.request(
            "POST",
            f"/api/projects/{project_id}/requirements/{draft['id']}/approval",
            {"version": draft["version"], "confirmed": True},
        )

        check_approval(draft, approval)
        record["approval"] = {key: approval.get(key) for key in ("document_id", "version", "approved_at")}
        record["approved_scenarios"] = record["draft_scenarios"]
        record["milestones"].append("approved")

        # 5. Generate code artifact
        t2 = time.monotonic()
        gen = client.request(
            "POST",
            f"/api/projects/{project_id}/generations",
            {"request_id": str(uuid4()), "document_id": draft["id"], "version": draft["version"]},
        )
        gen_id = gen["id"]
        record["generation_id"] = gen_id
        gen = poll_until(
            lambda: client.request("GET", f"/api/projects/{project_id}/generations/{gen_id}"),
            lambda row: row.get("status") in GENERATION_TERMINAL,
            poll_interval=poll_interval,
            timeout_seconds=stage_timeout,
            label=f"generation {gen_id}",
        )
        record["stage_latencies_ms"]["generation"] = int((time.monotonic() - t2) * 1000)
        if gen.get("id") != gen_id:
            raise ValueError("Generation response ID does not match reservation")
        record["generation_model"] = gen.get("model")
        if gen.get("status") != "completed":
            record["outcome"] = "generation_failed"
            record["reason"] = str(gen.get("error") or gen.get("status"))
            return record

        record["milestones"].append("generated")
        # 6. Independent QA verification
        t3 = time.monotonic()
        if qa_next_active:
            qa = client.request("POST", "/api/qa-next/runs", {"generation_id": gen_id})
            qa_id = qa["id"]
            record["qa_run_id"] = qa_id
            record["milestones"].append("qa_requested")
            record["repair_attempts"] = None
            qa = poll_until(
                lambda: client.request("GET", f"/api/qa-next/runs/{qa_id}"),
                lambda row: row.get("status") in QA_NEXT_TERMINAL,
                poll_interval=poll_interval,
                timeout_seconds=stage_timeout,
                label=f"qa-next run {qa_id}",
            )
            if (qa.get("id") != qa_id or qa.get("generation_id") != gen_id
                    or qa.get("document_id") != draft["id"] or qa.get("version") != draft["version"]):
                raise ValueError("QA result is not for the requested run and generation")
            record["preflight_id"] = qa.get("preflight_id")
            record["repair_attempts"] = repair_count(qa, True)
            if not isinstance(qa.get("steps"), list) or (qa["status"] == "passed" and not qa["steps"]):
                raise ValueError("Missing QA step evidence. Check the QA Next response contract.")
            if qa.get("steps"):
                record["milestones"].append("qa_steps")
            status = qa.get("status")
            record["outcome"] = f"qa_{status}" if status in QA_NEXT_TERMINAL else "qa_error"
            record["reason"] = str(qa.get("reason") or "")
        else:
            qa = client.request(
                "POST",
                f"/api/projects/{project_id}/generations/{gen_id}/verifications",
                {"request_id": str(uuid4())},
            )
            qa_id = qa["id"]
            record["qa_run_id"] = qa_id
            record["milestones"].append("qa_requested")
            record["repair_attempts"] = None
            qa = poll_until(
                lambda: client.request("GET", f"/api/projects/{project_id}/generations/{gen_id}/verifications/{qa_id}"),
                lambda row: row.get("status") in LEGACY_QA_TERMINAL,
                poll_interval=poll_interval,
                timeout_seconds=stage_timeout,
                label=f"verification {qa_id}",
            )
            record["repair_attempts"] = repair_count(qa, False)
            if not isinstance(qa.get("attempts"), list) or (qa["status"] == "passed" and not qa["attempts"]):
                raise ValueError("Missing legacy verification attempts.")
            if qa.get("attempts"):
                record["milestones"].append("qa_steps")
            status = qa.get("status")
            record["outcome"] = f"qa_{status}" if status in LEGACY_QA_TERMINAL else "qa_error"
            record["reason"] = str(qa.get("error") or qa.get("help") or "")
        record["stage_latencies_ms"]["qa"] = int((time.monotonic() - t3) * 1000)
        return record
    except Exception as exc:
        record["outcome"] = "error"
        record["reason"] = str(exc)
        return record
    finally:
        record["total_duration_ms"] = int((time.monotonic() - started) * 1000)


def _generate_and_review_draft(
    client: Client, project_id: int, *, poll_interval: float, timeout: float
) -> tuple[dict, dict]:
    draft = client.request(
        "POST",
        f"/api/projects/{project_id}/requirements",
        {"request_id": str(uuid4())},
        timeout=timeout,
    )
    draft_id = draft["id"]
    draft = poll_until(
        lambda: client.request("GET", f"/api/projects/{project_id}/requirements/{draft_id}"),
        lambda row: row.get("status") in DRAFT_TERMINAL,
        poll_interval=poll_interval,
        timeout_seconds=timeout,
        label=f"requirement draft {draft_id}",
    )
    if draft.get("status") != "completed":
        return draft, {}
    review = client.request("GET", f"/api/projects/{project_id}/requirements/{draft_id}/review")
    return draft, review


def summarize_results(results: list[dict]) -> dict:
    total = len(results)
    reach = {name: sum(name in reached(row) for row in results) for name in MILESTONES}
    qa_executed = reach["qa_steps"]
    passed = sum(1 for r in results if r["outcome"] == "qa_passed")
    held = sum(1 for r in results if r["outcome"] == "qa_held")
    failed = sum(1 for r in results if r["outcome"] == "qa_failed")
    pre_qa_failures = total - reach["qa_requested"]
    total_ms = sum(r.get("total_duration_ms", 0) for r in results)
    counts = [r.get("repair_attempts", 0) for r in results]
    total_repairs = None if None in counts else sum(counts)

    by_stage: dict[str, dict] = {}
    for stage_num in sorted({r["stage"] for r in results}):
        subset = [r for r in results if r["stage"] == stage_num]
        s_total = len(subset)
        s_passed = sum(1 for r in subset if r["outcome"] == "qa_passed")
        s_held = sum(1 for r in subset if r["outcome"] == "qa_held")
        s_exec = sum("qa_steps" in reached(r) for r in subset)
        by_stage[str(stage_num)] = {
            "stage_name": subset[0]["stage_name"],
            "total": s_total,
            "qa_executed": s_exec,
            "passed": s_passed,
            "held": s_held,
            "reached": {key: sum(key in reached(row) for row in subset) for key in MILESTONES},
            "pass_rate_over_total": round(s_passed / s_total, 4) if s_total else 0.0,
        }

    return {
        "total_cases": total,
        "reached": reach,
        "reach_rates": {k: round(v / total, 4) if total else None for k, v in reach.items()},
        "qa_executed": qa_executed,
        "passed": passed,
        "held": held,
        "failed": failed,
        "stopped": sum(r["outcome"] == "qa_stopped" for r in results),
        "errors": sum(r["outcome"] == "error" for r in results),
        "settlement_errors": sum("settlement_error" in r for r in results),
        "skipped": sum(r["outcome"] == "skipped" for r in results),
        "first_pass": sum(r["outcome"] == "qa_passed" and r.get("repair_attempts") == 0 for r in results),
        "after_repair_pass": sum(r["outcome"] == "qa_passed" and (r.get("repair_attempts") or 0) > 0 for r in results),
        "pre_qa_blocked_or_failed": pre_qa_failures,
        "pass_rate_over_total": round(passed / total, 4) if total else 0.0,
        "pass_rate_over_executed": round(passed / qa_executed, 4) if qa_executed else None,
        "total_repair_attempts": total_repairs,
        "total_duration_ms": total_ms,
        "mean_duration_ms": int(total_ms / total) if total else 0,
        "by_stage": by_stage,
    }


def compare_reports(current: dict, baseline: dict) -> dict:
    validate_cohort(current["results"], baseline["results"])
    base_cases = {c["id"]: c for c in baseline.get("results", [])}
    transitions: list[dict] = []
    regressed: list[str] = []
    improved: list[str] = []
    def rank(steps):
        return max((i for i, key in enumerate(MILESTONES) if key in steps), default=-1)

    for item in current["results"]:
        cid = item["id"]
        prev = base_cases[cid]
        before, after = reached(prev), reached(item)
        if rank(after) < rank(before):
            state = "regressed"
            regressed.append(cid)
        elif rank(after) > rank(before):
            state = "improved"
            improved.append(cid)
        else:
            state = "unchanged" if item["outcome"] == prev["outcome"] else "changed"
        transitions.append(
            {
                "id": cid,
                "previous": prev["outcome"],
                "gained": [key for key in MILESTONES if key in after - before],
                "lost": [key for key in MILESTONES if key in before - after],
                "current": item["outcome"],
                "delta": state,
            }
        )
    cur_rate = summarize_results(current["results"])["pass_rate_over_total"]
    base_rate = summarize_results(baseline["results"])["pass_rate_over_total"]
    return {
        "baseline_generated_at": baseline.get("generated_at"),
        "baseline_revision": (baseline.get("environment") or {}).get("api_revision"),
        "pass_rate_delta": round(cur_rate - base_rate, 4),
        "improved": improved,
        "regressed": regressed,
        "transitions": transitions,
    }


def restore_case(row, trace):
    """Recover the v1 counters only where the archived evidence proves them."""
    drafts = [d for d in trace["drafts"] if d["id"] == row["document_id"]]
    if len(drafts) != 1 or (drafts[0]["project_id"], drafts[0]["version"], drafts[0]["status"]) != (
        row["project_id"], row["document_version"], "completed"
    ):
        raise ValueError("Archive must contain the exact completed project draft and version.")
    draft = drafts[0]
    approvals = [a for a in trace["approvals"] if a["document_id"] == draft["id"]]
    if row["outcome"] != "blocked_open_questions" or approvals or row.get("generation_id") or row.get("qa_run_id"):
        raise ValueError("Only unapproved v1 drafts can be reconstructed without per-run QA evidence.")
    if any(g["document_id"] == draft["id"] for g in trace["generations"]):
        raise ValueError("Archived generation contradicts the blocked draft.")
    count = sum(len(item["scenarios"]) for item in draft["content"]["requirements"])
    return dict(row, approval=None, draft_scenarios=count, approved_scenarios=0, repair_attempts=0,
                milestones=["interviewed", "drafted"], model_timing=None)


def restore_archive(path):
    with zipfile.ZipFile(path) as archive:
        raw = archive.read("baseline/eval-report.json")
        report = json.loads(raw)
        revision = archive.read("revision.txt").decode().strip()
        if (report["spec"] != "EVAL-001" or report["schema_version"] != 1
                or revision != report["environment"]["api_revision"] or archive.read("eval.exit").strip() != b"0"):
            raise ValueError("Expected a completed v1 EVAL-001 archive with matching revision.")
        trace = json.loads(archive.read("evidence/trace.json"))
        rows = [restore_case(row, trace) for row in report["results"]]
    validate_cohort(rows, rows)
    if len(rows) != report["summary"]["total_cases"]:
        raise ValueError("Original denominator does not match archived results.")
    return dict(report, schema_version=2, results=rows, summary=summarize_results(rows), comparison=None,
                source_report_sha256=hashlib.sha256(raw).hexdigest())


def wait_for_idle(client, poll_interval, stage_timeout):
    def activity():
        state = client.request("GET", "/api/qa-next/runs/activity", timeout=15)
        if not isinstance(state, dict) or state.get("status") not in ("busy", "idle"):
            raise ValueError("Cannot verify QA activity. Check the QA Next server version.")
        return state

    poll_until(activity, lambda state: state["status"] == "idle", poll_interval=poll_interval,
               timeout_seconds=stage_timeout, label="execution, repair and follow-up QA")


def run_batch(client, cases, compose, **options):
    results = []
    blocked = False
    for case in cases:
        if blocked:
            row = case_record(case, options["qa_next_active"])
            row.update(outcome="skipped", reason="Previous case did not reach a verified idle state.")
        else:
            row = measured_case(client, case, compose, **options)
            blocked = "settlement_error" in row
        results.append(row)
    return results


def follow_repairs(client, row):
    """After idle, follow only this preflight's retry and its descendant generations."""
    gid = row["generation_id"]
    seen = set()
    chain = []
    total = 0
    while True:
        if gid in seen:
            raise ValueError("Cyclic QA revision chain")
        seen.add(gid)
        runs = client.request("GET", f"/api/qa-next/runs?generation_id={gid}")
        if not isinstance(runs, list) or any(not isinstance(r, dict) for r in runs):
            raise ValueError("Invalid QA history")
        candidates = [r for r in runs if r.get("generation_id") == gid]
        if not chain:
            roots = [r for r in candidates if r.get("id") == row["qa_run_id"]]
            if len(roots) != 1 or not roots[0].get("preflight_id"):
                raise ValueError("Missing QA preflight")
            root = roots[0]
            candidates = [r for r in candidates if r.get("execution_failure_id")
                          and r.get("retry_of") == root["preflight_id"]]
            if not candidates:
                return
            total = repair_count(root, True)
        else:
            candidates = [r for r in candidates if not r.get("preflight_id")]
        if len(candidates) != 1:
            raise ValueError("Missing or ambiguous follow-up QA run")
        run = candidates[0]
        if (not run.get("id") or run.get("document_id") != row["document_id"]
                or run.get("version") != row["document_version"]
                or run.get("status") not in QA_NEXT_TERMINAL or not isinstance(run.get("steps"), list)
                or (run["status"] == "passed" and not run["steps"])):
            raise ValueError("Invalid follow-up QA evidence")
        count = repair_count(run, True)
        total += count
        target = run.get("result_generation_id")
        chain.append({k: run.get(k) for k in ("id", "generation_id", "result_generation_id",
                                              "execution_failure_id", "status", "repairs", "reason")})
        if not run.get("execution_failure_id") or not target:
            break
        if count != 1 or run["status"] != "failed":
            raise ValueError("Invalid execution repair handoff")
        gid = target
    row.update(followup_runs=chain, final_qa_run_id=run["id"], final_generation_id=target or gid,
               repair_attempts=total, outcome="qa_" + run["status"], reason=run.get("reason") or "")
    if run["steps"] and "qa_steps" not in row["milestones"]:
        row["milestones"].append("qa_steps")


def measured_case(client, case, compose, **options):
    cmd = [*compose, "exec", "-T", "backend", "python", "-m", "dev_agent.platform.models.timing"]
    if compose:
        subprocess.run([*cmd, "start"], check=True)
    try:
        row = run_case(client, case, **options)
        if options.get("qa_next_active"):
            # The original run may already be held while another worker owns its repair.
            start = time.monotonic()
            try:
                wait_for_idle(client, options["poll_interval"], options["stage_timeout"])
                if row.get("preflight_id") and row["outcome"] == "qa_held" and "qa_steps" not in row["milestones"]:
                    follow_repairs(client, row)
            except (ApiError, OSError, ValueError) as exc:
                row["repair_attempts"] = None
                row["settlement_error"] = str(exc)
                row["reason"] = f"{row.get('reason', '')} QA settlement failed: {exc}".strip()
            elapsed = int((time.monotonic() - start) * 1000)
            row["stage_latencies_ms"]["settlement"] = elapsed
            row["total_duration_ms"] += elapsed
    finally:
        if compose:
            raw = subprocess.check_output([*cmd, "finish"], text=True)
    events = [json.loads(line) for line in raw.splitlines()] if compose else []
    row["model_timing"] = None
    if events:
        row["model_timing"] = {
            "events": events,
            **{phase + "_ms": round(sum(e["duration_ms"] for e in events if e["phase"] == phase), 3)
               for phase in ("prepare", "inference_http")},
        }
    return row


def render_report_markdown(report: dict) -> str:
    s = report["summary"]
    env = report["environment"]
    exec_rate = (
        f"{s['pass_rate_over_executed'] * 100:.1f}%"
        if s["pass_rate_over_executed"] is not None
        else "N/A (미실행)"
    )
    lines = [
        "# EVAL-001 자동 벤치마크 보고서",
        "",
        f"- **생성 시각 (UTC)**: `{report['generated_at']}`",
        f"- **대상 서버 / 리비전**: `{env['base_url']}` (`{env['api_revision']}`)",
        f"- **QA 모드**: `{'qa-next' if env['qa_next_active'] else 'legacy'}` · **필터**: split=`{report['filters']['split']}`, stages=`{report['filters']['stages']}`",
        f"- **전체 통과율 (전체 분모 기준)**: **{s['passed']}/{s['total_cases']} ({s['pass_rate_over_total'] * 100:.1f}%)** · QA 실행 대비: {exec_rate}",
        f"- **상태 분포**: passed `{s['passed']}`, held `{s['held']}`, failed `{s['failed']}`, pre-QA 중단/실패 `{s['pre_qa_blocked_or_failed']}` · 기록된 수정본 `{s['total_repair_attempts'] if s['total_repair_attempts'] is not None else '미확인'}`",
        "",
        f"- 최초 통과 {s['first_pass']}건 · 수정 후 통과 {s['after_repair_pass']}건 · 중지 {s['stopped']}건 · 오류 {s['errors']}건",
        "",
        f"- 후속 작업 종료 확인 실패 {s['settlement_errors']}건 · 미실행 {s['skipped']}건",
        "",
        "## 작업 흐름별 도달 건수와 비율",
        "",
        *[f"- {key}  {count}/{s['total_cases']} ({s['reach_rates'][key]:.1%})" for key, count in s["reached"].items()],
        "",
        "## 단계별 결과",
        "",
        "| 단계 | 영역 | 전체 | QA 실행 | 통과 | 보류 | 전체 대비 통과율 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for st, info in s["by_stage"].items():
        lines.append(
            f"| {st} | {info['stage_name']} | {info['total']} | {info['qa_executed']} | {info['passed']} | {info['held']} | {info['pass_rate_over_total'] * 100:.1f}% |"
        )

    lines.extend(
        [
            "",
            "## 케이스별 상세",
            "",
            "| ID | 단계 | split | 결과 | 초안/승인 시나리오 | 수정본 | 소요(ms) | 비고 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for r in report["results"]:
        reason = (r.get("reason") or "-").replace("\n", " ")[:120]
        lines.append(
            f"| `{r['id']}` | {r['stage']} | `{r['split']}` | **{r['outcome']}** | {r['draft_scenarios']}/{r['approved_scenarios']} | {r['repair_attempts'] if r['repair_attempts'] is not None else '미확인'} | {r['total_duration_ms']} | {reason} |"
        )

    lines.extend(["", "## 모델 시간과 관측 범위", "",
                  "준비 시간에는 역할 전환 대기가 포함됩니다. 추론 요청은 HTTP 왕복 시간이며 순수 GPU 연산 시간은 측정하지 않습니다.",
                  "과거 기록에 없는 시간은 미측정으로 표시합니다. 단계별 시간에 모델 호출이 이미 포함됩니다.", ""])
    for row in report["results"]:
        times = row.get("model_timing")
        label = (f"모델 준비 {times['prepare_ms']} ms, 추론 요청 {times['inference_http_ms']} ms"
                 if times else "모델 준비·추론 요청 분리 미측정")
        lines.append(f"- {row['id']} · {label} · 단계별 ms {row['stage_latencies_ms']}")
    if report.get("source_report_sha256"):
        lines.append(f"- 기존 증거 재집계 · 원본 SHA256 `{report['source_report_sha256']}`")
    comp = report.get("comparison")
    if comp:
        lines.extend(
            [
                "",
                "## 기준선 대비 회귀 비교",
                "",
                f"- 기준선 리비전: `{comp['baseline_revision']}` (`{comp['baseline_generated_at']}`)",
                f"- 전체 통과율 변화: `{comp['pass_rate_delta'] * 100:+.1f}%p`",
                f"- 개선: `{', '.join(comp['improved']) or '없음'}` · 회귀: `{', '.join(comp['regressed']) or '없음'}`",
            ]
        )

    lines.extend(
        [
            "",
            "## 미검증 범위 (EVAL-001 / CORE-006)",
            "",
            "- 자동 벤치마크는 운영자의 실제 미리보기 직접 조작 및 납품 승인(CORE-006)을 대체하지 않습니다.",
            "- 외부 네트워크가 차단된 생성 실행 환경에서는 Stage 3·4의 실제 외부 API 연동이 실패하거나 보류될 수 있으며 분모에서 제외하지 않습니다.",
        ]
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="Run EVAL-001 automated benchmark against a running instance.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--cases-file", default=str(repo_root / "config/evals/eval-001-cases.json"))
    parser.add_argument("--stages", default="", help="Comma-separated stage numbers, e.g. 1,2")
    parser.add_argument("--split", choices=("dev", "eval", "all"), default="all")
    parser.add_argument("--cases", default="", help="Comma-separated case IDs")
    parser.add_argument("--poll-interval", type=float, default=2.0)
    parser.add_argument("--timeout", type=float, default=600.0)
    parser.add_argument("--compare", default="", help="Optional path to baseline eval-report.json")
    parser.add_argument("--out", default="", help="Output directory outside repository")
    parser.add_argument("--check-host", action="store_true", help="Check DGX Compose settings and images without sending cases")
    parser.add_argument("--dgx", action="store_true", help="Require local DGX host checks and matching deployed revisions")
    parser.add_argument("--preview-evidence", type=pathlib.Path, help="Score independent manual observations offline without changing the benchmark")
    parser.add_argument("--restore-archive", type=pathlib.Path, help="Rebuild blocked v1 baselines from their original DGX evidence ZIP offline")
    parser.add_argument("--dry-run", action="store_true", help="List selected cases without calling the server")
    args = parser.parse_args(argv)

    if args.preview_evidence:
        if args.restore_archive or args.check_host or args.dgx or args.compare or args.dry_run:
            parser.error("Review preview evidence separately from the automatic benchmark.")
        rows = json.loads(args.preview_evidence.read_text(encoding="utf-8"))
        verdicts = preview_results(rows)
        if not verdicts:
            parser.error("Missing preview observations.")
        print(json.dumps(verdicts, ensure_ascii=False, indent=2))
        return 0 if all(v == "passed" for v in verdicts.values()) else 1

    if args.restore_archive:
        if args.dgx or args.check_host or args.compare or args.dry_run or args.cases or args.stages or args.split != "all":
            parser.error("Restore the complete archive offline, without selection or live-run options.")
        return save_report(restore_archive(args.restore_archive), args.out)
    compose = []
    if args.out and any((pathlib.Path(args.out) / name).exists() for name in ("eval-report.json", "eval-report.md")):
        parser.error("Use a new --out directory to preserve the existing evidence.")
    if args.dgx or args.check_host:
        try:
            compose, revision = host_preflight(repo_root)
        except (OSError, subprocess.CalledProcessError, ValueError, KeyError) as error:
            parser.error(str(error))
        if args.check_host:
            print("PASS: DGX Compose, model configuration, source modes and QA images")
            return 0

    stages = {int(x.strip()) for x in args.stages.split(",") if x.strip()} or None
    case_ids = {x.strip() for x in args.cases.split(",") if x.strip()} or None
    selected = load_cases(pathlib.Path(args.cases_file), stages=stages, split=args.split, case_ids=case_ids)
    if not selected:
        print("FAIL: no eval cases matched the filter.", file=sys.stderr)
        return 2

    baseline = json.loads(pathlib.Path(args.compare).read_text(encoding="utf-8")) if args.compare else None
    try:
        validate_cohort(selected, baseline["results"] if baseline is not None else selected)
    except (KeyError, ValueError) as error:
        parser.error(str(error))
    if case_ids and case_ids != {item["id"] for item in selected}:
        parser.error("Some requested case IDs are missing from this stage/split.")
    if stages and not case_ids and stages != {item["stage"] for item in selected}:
        parser.error("Some requested stages have no cases.")
    if args.dry_run:
        print(f"DRY-RUN: {len(selected)} EVAL-001 cases selected:")
        for c in selected:
            print(f"  - [{c['stage']}:{c['split']}] {c['id']} ({c['title']})")
        return 0

    client = Client(args.base_url, timeout=args.timeout)
    try:
        env = capture_environment(client)
        if env["qa_next_active"]:
            wait_for_idle(client, args.poll_interval, args.timeout)
        if baseline and baseline.get("environment", {}).get("qa_next_active") != env["qa_next_active"]:
            parser.error("Baseline QA mode differs from the current run.")
        if args.dgx:
            with urllib.request.urlopen(client.base_url + "/revision.txt", timeout=10) as response:
                web = response.read(128).decode().strip()
            if (not revision or revision == "unknown" or revision != web or revision != env["api_revision"]
                    or not env["qa_next_active"] or env["model_runtime"]["mode"] != "automatic"):
                parser.error("Check DGX web/API revisions, automatic model manager and QA Next before evaluation.")
    except (ApiError, OSError, ValueError) as error:
        parser.error(str(error))
    results = run_batch(client, selected, compose, qa_next_active=env["qa_next_active"],
                        poll_interval=args.poll_interval, stage_timeout=args.timeout)
    report: dict = {
        "schema_version": 2,
        "spec": "EVAL-001",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "environment": env,
        "filters": {
            "split": args.split,
            "stages": sorted(stages) if stages else [1, 2, 3, 4],
            "cases": sorted(case_ids) if case_ids else None,
        },
        "summary": summarize_results(results),
        "results": results,
        "comparison": None,
    }
    if args.compare and not report["summary"]["settlement_errors"]:
        report["comparison"] = compare_reports(report, baseline)

    return save_report(report, args.out)


def save_report(report, output):
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    out_dir = (
        pathlib.Path(output).resolve()
        if output
        else pathlib.Path(tempfile.gettempdir()) / "dev-agent-evals" / f"eval-001-{stamp}"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "eval-report.json"
    md_path = out_dir / "eval-report.md"
    if json_path.exists() or md_path.exists():
        raise FileExistsError("Refusing to overwrite evidence. Use a new --out directory.")
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_report_markdown(report), encoding="utf-8")

    s = report["summary"]
    print(f"Eval JSON    : {json_path}")
    print(f"Eval Markdown: {md_path}")
    print(
        f"Summary      : passed {s['passed']}/{s['total_cases']} "
        f"({s['pass_rate_over_total'] * 100:.1f}%), held {s['held']}, failed {s['failed']}, "
        f"pre-QA {s['pre_qa_blocked_or_failed']}"
    )
    if s["errors"] or s["settlement_errors"]:
        return 2
    if report["comparison"] and report["comparison"]["regressed"]:
        print(f"REGRESSION   : {', '.join(report['comparison']['regressed'])}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
