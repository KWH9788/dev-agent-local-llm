#!/usr/bin/env python3
"""Automated EVAL-001 benchmark runner for local LLM instances.

Drives a running dev-agent-local-llm instance through natural-language interview,
requirement approval, code generation, and independent QA verification using only
natural-language briefs (never injecting test code or HTTP specs).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import sys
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
    status = {}
    runtime = {}
    qa_next_active = False
    try:
        status = client.request("GET", "/api/status", timeout=15.0)
    except Exception as exc:
        status = {"error": str(exc)}
    try:
        runtime = client.request("GET", "/api/model-runtime", timeout=15.0)
    except Exception as exc:
        runtime = {"error": str(exc)}
    try:
        cfg = client.request("GET", "/api/qa-next/runs/config", timeout=15.0)
        qa_next_active = bool(isinstance(cfg, dict) and cfg.get("active"))
    except Exception:
        qa_next_active = False
    return {
        "base_url": client.base_url,
        "api_revision": (status.get("api") or {}).get("revision") if isinstance(status, dict) else None,
        "document_model": status.get("document_model") if isinstance(status, dict) else None,
        "model_runtime": runtime,
        "qa_next_active": qa_next_active,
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
    record: dict = {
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
        "stage_latencies_ms": {},
        "reason": "",
    }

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
        record["approved_scenarios"] = sum(len(r.get("scenarios") or []) for r in reqs)

        if not review.get("can_approve"):
            record["outcome"] = "blocked_open_questions"
            record["reason"] = "; ".join(review.get("blockers") or ["approval blocked"])
            return record

        # 4. Approve exact immutable version
        client.request(
            "POST",
            f"/api/projects/{project_id}/requirements/{draft['id']}/approval",
            {"version": draft["version"], "confirmed": True},
        )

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
        record["generation_model"] = gen.get("model")
        if gen.get("status") != "completed":
            record["outcome"] = "generation_failed"
            record["reason"] = str(gen.get("error") or gen.get("status"))
            return record

        # 6. Independent QA verification
        t3 = time.monotonic()
        if qa_next_active:
            qa = client.request("POST", "/api/qa-next/runs", {"generation_id": gen_id})
            qa_id = qa["id"]
            record["qa_run_id"] = qa_id
            qa = poll_until(
                lambda: client.request("GET", f"/api/qa-next/runs/{qa_id}"),
                lambda row: row.get("status") in QA_NEXT_TERMINAL,
                poll_interval=poll_interval,
                timeout_seconds=stage_timeout,
                label=f"qa-next run {qa_id}",
            )
            builds = qa.get("builds") or []
            record["repair_attempts"] = max(0, len(builds) - 1) if isinstance(builds, list) else 0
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
            qa = poll_until(
                lambda: client.request("GET", f"/api/projects/{project_id}/generations/{gen_id}/verifications/{qa_id}"),
                lambda row: row.get("status") in LEGACY_QA_TERMINAL,
                poll_interval=poll_interval,
                timeout_seconds=stage_timeout,
                label=f"verification {qa_id}",
            )
            repairs = qa.get("repairs") or []
            record["repair_attempts"] = len(repairs) if isinstance(repairs, list) else 0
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
    qa_executed = sum(1 for r in results if r["outcome"].startswith("qa_"))
    passed = sum(1 for r in results if r["outcome"] == "qa_passed")
    held = sum(1 for r in results if r["outcome"] == "qa_held")
    failed = sum(1 for r in results if r["outcome"] == "qa_failed")
    pre_qa_failures = total - qa_executed
    total_ms = sum(r.get("total_duration_ms", 0) for r in results)
    total_repairs = sum(r.get("repair_attempts", 0) for r in results)

    by_stage: dict[str, dict] = {}
    for stage_num in sorted({r["stage"] for r in results}):
        subset = [r for r in results if r["stage"] == stage_num]
        s_total = len(subset)
        s_passed = sum(1 for r in subset if r["outcome"] == "qa_passed")
        s_held = sum(1 for r in subset if r["outcome"] == "qa_held")
        s_exec = sum(1 for r in subset if r["outcome"].startswith("qa_"))
        by_stage[str(stage_num)] = {
            "stage_name": subset[0]["stage_name"],
            "total": s_total,
            "qa_executed": s_exec,
            "passed": s_passed,
            "held": s_held,
            "pass_rate_over_total": round(s_passed / s_total, 4) if s_total else 0.0,
        }

    return {
        "total_cases": total,
        "qa_executed": qa_executed,
        "passed": passed,
        "held": held,
        "failed": failed,
        "pre_qa_blocked_or_failed": pre_qa_failures,
        "pass_rate_over_total": round(passed / total, 4) if total else 0.0,
        "pass_rate_over_executed": round(passed / qa_executed, 4) if qa_executed else None,
        "total_repair_attempts": total_repairs,
        "total_duration_ms": total_ms,
        "mean_duration_ms": int(total_ms / total) if total else 0,
        "by_stage": by_stage,
    }


def compare_reports(current: dict, baseline: dict) -> dict:
    base_cases = {c["id"]: c for c in baseline.get("results", [])}
    transitions: list[dict] = []
    regressed: list[str] = []
    improved: list[str] = []
    for item in current.get("results", []):
        cid = item["id"]
        prev = base_cases.get(cid)
        if not prev:
            state = "new"
        elif prev["outcome"] == "qa_passed" and item["outcome"] != "qa_passed":
            state = "regressed"
            regressed.append(cid)
        elif prev["outcome"] != "qa_passed" and item["outcome"] == "qa_passed":
            state = "improved"
            improved.append(cid)
        else:
            state = "unchanged"
        transitions.append(
            {
                "id": cid,
                "previous": prev["outcome"] if prev else None,
                "current": item["outcome"],
                "delta": state,
            }
        )
    cur_rate = current["summary"]["pass_rate_over_total"]
    base_rate = baseline["summary"]["pass_rate_over_total"]
    return {
        "baseline_generated_at": baseline.get("generated_at"),
        "baseline_revision": (baseline.get("environment") or {}).get("api_revision"),
        "pass_rate_delta": round(cur_rate - base_rate, 4),
        "improved": improved,
        "regressed": regressed,
        "transitions": transitions,
    }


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
        f"- **상태 분포**: passed `{s['passed']}`, held `{s['held']}`, failed `{s['failed']}`, pre-QA 중단/실패 `{s['pre_qa_blocked_or_failed']}` · 총 수정 시도 `{s['total_repair_attempts']}`회",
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
            "| ID | 단계 | split | 결과 | 수정 횟수 | 소요(ms) | 비고 |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for r in report["results"]:
        reason = (r.get("reason") or "-").replace("\n", " ")[:120]
        lines.append(
            f"| `{r['id']}` | {r['stage']} | `{r['split']}` | **{r['outcome']}** | {r['repair_attempts']} | {r['total_duration_ms']} | {reason} |"
        )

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
    parser.add_argument("--dry-run", action="store_true", help="List selected cases without calling the server")
    args = parser.parse_args(argv)

    stages = {int(x.strip()) for x in args.stages.split(",") if x.strip()} or None
    case_ids = {x.strip() for x in args.cases.split(",") if x.strip()} or None
    selected = load_cases(pathlib.Path(args.cases_file), stages=stages, split=args.split, case_ids=case_ids)
    if not selected:
        print("FAIL: no eval cases matched the filter.", file=sys.stderr)
        return 2

    if args.dry_run:
        print(f"DRY-RUN: {len(selected)} EVAL-001 cases selected:")
        for c in selected:
            print(f"  - [{c['stage']}:{c['split']}] {c['id']} ({c['title']})")
        return 0

    client = Client(args.base_url, timeout=args.timeout)
    env = capture_environment(client)
    results = [
        run_case(
            client,
            case,
            qa_next_active=env["qa_next_active"],
            poll_interval=args.poll_interval,
            stage_timeout=args.timeout,
        )
        for case in selected
    ]
    report: dict = {
        "schema_version": 1,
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
    if args.compare:
        baseline = json.loads(pathlib.Path(args.compare).read_text(encoding="utf-8"))
        report["comparison"] = compare_reports(report, baseline)

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    out_dir = (
        pathlib.Path(args.out).resolve()
        if args.out
        else pathlib.Path(tempfile.gettempdir()) / "dev-agent-evals" / f"eval-001-{stamp}"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "eval-report.json"
    md_path = out_dir / "eval-report.md"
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
    if report["comparison"] and report["comparison"]["regressed"]:
        print(f"REGRESSION   : {', '.join(report['comparison']['regressed'])}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
