#!/usr/bin/env python3
"""Verification-first runner and evidence collector (pstack-style).

Inspects changed files, maps them to domain checks from repository-map.md,
runs deterministic checks (plus optional live read-only HTTP surface probes),
and writes structured JSON + PR-ready Markdown evidence outside the repo.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

OX_VERSION = "1.100.0"

DOMAIN_PREFIXES: tuple[tuple[str, str], ...] = (
    ("src/backend/dev_agent/engines/requirements/", "requirements"),
    ("src/frontend/src/engines/requirements/", "requirements"),
    ("tests/backend/unit/requirements/", "requirements"),
    ("src/backend/dev_agent/engines/development/", "development"),
    ("src/frontend/src/engines/development/", "development"),
    ("tests/backend/unit/development/", "development"),
    ("src/backend/dev_agent/engines/qa/", "qa"),
    ("src/frontend/src/engines/qa/", "qa"),
    ("tests/backend/unit/qa/", "qa"),
    ("tests/e2e/", "qa"),
    ("tests/runtime/", "qa"),
    ("src/backend/dev_agent/platform/", "platform"),
    ("src/frontend/src/platform/", "platform"),
    ("tests/backend/unit/platform/", "platform"),
    ("src/backend/dev_agent/main.py", "platform"),
    ("src/backend/dev_agent/wiring.py", "platform"),
    ("src/frontend/src/main.jsx", "frontend"),
    ("src/frontend/", "frontend"),
    ("tests/frontend/", "frontend"),
    ("config/", "config"),
    ("scripts/", "scripts"),
    (".github/", "config"),
    ("docs/", "docs"),
)

LIVE_PROBES: tuple[tuple[str, str, str], ...] = (
    ("health_live", "/api/health/live", "json"),
    ("health_ready", "/api/health/ready", "json"),
    ("status", "/api/status", "json"),
    ("model_runtime", "/api/model-runtime", "json"),
    ("revision", "/revision.txt", "text"),
    ("home_page", "/", "html"),
    ("qa_next_page", "/qa-next", "html"),
)


def git_output(root: pathlib.Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        return ""
    return proc.stdout.strip()


def detect_changed_files(root: pathlib.Path, base_ref: str) -> list[str]:
    files: set[str] = set()
    for args in (
        ("diff", "--name-only", f"{base_ref}...HEAD"),
        ("diff", "--name-only"),
        ("diff", "--cached", "--name-only"),
        ("ls-files", "--others", "--exclude-standard"),
    ):
        out = git_output(root, *args)
        for line in out.splitlines():
            clean = line.strip().replace("\\", "/")
            if clean:
                files.add(clean)
    return sorted(files)


def detect_changed_domains(files: list[str]) -> list[str]:
    domains: set[str] = set()
    for path in files:
        norm = path.replace("\\", "/")
        matched = False
        for prefix, domain in DOMAIN_PREFIXES:
            if norm == prefix or norm.startswith(prefix):
                domains.add(domain)
                matched = True
                break
        if norm.startswith("src/frontend/") or norm.startswith("tests/frontend/"):
            domains.add("frontend")
        if not matched and norm.endswith(".md"):
            domains.add("docs")
    return sorted(domains)


def find_ruff() -> str | None:
    found = shutil.which("ruff")
    if found:
        return found
    temp_root = pathlib.Path(tempfile.gettempdir())
    bin_dir = "Scripts" if sys.platform.startswith("win") else "bin"
    ext = ".exe" if sys.platform.startswith("win") else ""
    for candidate in sorted(temp_root.glob("dev-agent-ruff-*"), reverse=True):
        exe = candidate / bin_dir / f"ruff{ext}"
        if exe.is_file():
            return str(exe)
    return None


def build_verification_plan(
    root: pathlib.Path,
    domains: list[str],
    *,
    mode: str = "quick",
    include_all_linters: bool = False,
) -> list[dict]:
    domain_set = set(domains)
    py = sys.executable
    plan: list[dict] = [
        {
            "name": "guardrails",
            "cmd": [py, str(root / "scripts/check-guardrails.py"), "--root", str(root)],
            "required": True,
        },
        {
            "name": "git-whitespace",
            "cmd": ["git", "diff", "--check"],
            "required": True,
        },
        {
            "name": "tooling-unit-tests",
            "cmd": [
                py,
                "-m",
                "unittest",
                "-v",
                str(root / "tests/backend/unit/platform/test_verify_and_collect.py"),
                str(root / "tests/backend/unit/platform/test_eval_runner.py"),
                str(root / "tests/backend/unit/platform/test_domain_boundaries.py"),
            ],
            "required": True,
        },
    ]

    ruff_bin = find_ruff()
    if ruff_bin:
        plan.append(
            {
                "name": "ruff",
                "cmd": [ruff_bin, "check", "src/backend", "tests/backend", "scripts"],
                "required": True,
            }
        )
    else:
        plan.append(
            {
                "name": "ruff",
                "cmd": ["ruff", "check", "src/backend", "tests/backend", "scripts"],
                "required": False,
                "skip_reason": "ruff executable not found on PATH",
            }
        )

    need_frontend_lint = include_all_linters or not domain_set or bool(domain_set & {"frontend", "config", "scripts"})
    if need_frontend_lint:
        npx = shutil.which("npx")
        if npx:
            plan.append(
                {
                    "name": "oxlint",
                    "cmd": [
                        npx,
                        "--yes",
                        f"oxlint@{OX_VERSION}",
                        "-c",
                        ".oxlintrc.json",
                        "--deny-warnings",
                        "src/frontend/src",
                        "tests/frontend",
                    ],
                    "required": True,
                }
            )
        else:
            plan.append(
                {
                    "name": "oxlint",
                    "cmd": ["npx", "oxlint"],
                    "required": False,
                    "skip_reason": "npx executable not found on PATH",
                }
            )

    if mode == "full":
        docker = shutil.which("docker")
        bash = shutil.which("bash")
        runners: list[tuple[str, str]] = []
        if not domain_set or domain_set & {"platform", "config", "frontend"}:
            runners.append(("docker-foundation", "tests/runners/test-foundation.sh"))
        if not domain_set or domain_set & {"requirements", "development", "qa", "platform", "frontend"}:
            runners.append(("docker-interview", "tests/runners/test-interview.sh"))
        if not domain_set or domain_set & {"development", "scripts"}:
            runners.append(("docker-code-runner", "tests/runners/test-code-runner.sh"))
        if not domain_set or domain_set & {"platform", "config"}:
            runners.append(("docker-model-lifecycle", "tests/runners/test-model-lifecycle.sh"))
        if domain_set & {"qa", "config"}:
            runners.append(("docker-preview-dns", "tests/runners/test-preview-dns.sh"))

        for name, rel_script in runners:
            if docker and bash:
                plan.append({"name": name, "cmd": [bash, rel_script], "required": True})
            else:
                plan.append(
                    {
                        "name": name,
                        "cmd": ["bash", rel_script],
                        "required": False,
                        "skip_reason": "docker or bash not available on this host",
                    }
                )
    return plan


def run_step(root: pathlib.Path, step: dict) -> dict:
    if step.get("skip_reason"):
        return {
            "name": step["name"],
            "command": " ".join(step["cmd"]),
            "status": "skipped",
            "exit_code": None,
            "duration_ms": 0,
            "reason": step["skip_reason"],
            "output_tail": "",
        }
    started = time.monotonic()
    proc = subprocess.run(
        step["cmd"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    elapsed_ms = int((time.monotonic() - started) * 1000)
    combined = (proc.stdout + "\n" + proc.stderr).strip()
    tail_lines = combined.splitlines()[-30:]
    return {
        "name": step["name"],
        "command": " ".join(step["cmd"]),
        "status": "passed" if proc.returncode == 0 else "failed",
        "exit_code": proc.returncode,
        "duration_ms": elapsed_ms,
        "output_tail": "\n".join(tail_lines),
    }


def probe_live_surface(base_url: str, out_dir: pathlib.Path, timeout: float = 10.0) -> dict:
    base = base_url.rstrip("/")
    probes_dir = out_dir / "probes"
    probes_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []
    api_revision = None
    web_revision = None

    for name, path, kind in LIVE_PROBES:
        url = base + path
        started = time.monotonic()
        status_code = None
        error_msg = ""
        parsed = None
        raw_body = ""
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/json, text/html, text/plain"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status_code = resp.status
                raw_body = resp.read(262144).decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            status_code = exc.code
            raw_body = exc.read(65536).decode("utf-8", errors="replace")
            error_msg = f"HTTP {exc.code}"
        except Exception as exc:
            error_msg = str(exc)

        elapsed_ms = int((time.monotonic() - started) * 1000)
        ok = status_code == 200 and not error_msg
        if ok and kind == "json":
            try:
                parsed = json.loads(raw_body)
            except json.JSONDecodeError as exc:
                ok = False
                error_msg = f"Invalid JSON: {exc}"
        elif ok and kind == "html":
            if "<html" not in raw_body.lower() and "<!doctype" not in raw_body.lower():
                ok = False
                error_msg = "Response did not look like HTML"

        if name == "status" and isinstance(parsed, dict):
            api_revision = (parsed.get("api") or {}).get("revision")
        if name == "revision" and ok:
            web_revision = raw_body.strip()

        snapshot_ext = "json" if kind == "json" else ("html" if kind == "html" else "txt")
        (probes_dir / f"{name}.{snapshot_ext}").write_text(raw_body, encoding="utf-8")
        results.append(
            {
                "name": name,
                "path": path,
                "status": "passed" if ok else "failed",
                "http_status": status_code,
                "duration_ms": elapsed_ms,
                "error": error_msg,
            }
        )

    revision_match = None
    if api_revision is not None and web_revision is not None:
        revision_match = api_revision == web_revision

    failed = any(item["status"] == "failed" for item in results) or (revision_match is False)
    return {
        "base_url": base,
        "status": "failed" if failed else "passed",
        "api_revision": api_revision,
        "web_revision": web_revision,
        "revision_match": revision_match,
        "probes": results,
    }


def render_markdown(bundle: dict) -> str:
    lines = [
        "## 검증 증거 요약 (verify-and-collect)",
        "",
        f"- **시각 (UTC)**: `{bundle['generated_at']}`",
        f"- **브랜치 / SHA**: `{bundle['branch']}` (`{bundle['git_sha']}`)",
        f"- **모드**: `{bundle['mode']}` · **변경 도메인**: `{', '.join(bundle['changed_domains']) or 'none'}`",
        f"- **전체 판정**: **{bundle['overall_status'].upper()}**",
        "",
        "| 검사 | 상태 | 종료 코드 | 소요(ms) | 비고 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for check in bundle["checks"]:
        note = check.get("reason") or ("OK" if check["status"] == "passed" else "실패 — evidence.json 확인")
        code = "-" if check["exit_code"] is None else str(check["exit_code"])
        lines.append(f"| `{check['name']}` | **{check['status']}** | {code} | {check['duration_ms']} | {note} |")

    live = bundle.get("live_probe")
    if live:
        lines.extend(
            [
                "",
                f"### 라이브 표면 관측 (`{live['base_url']}`)",
                f"- 판정: **{live['status'].upper()}** · API revision: `{live['api_revision']}` · Web revision: `{live['web_revision']}` · 일치: `{live['revision_match']}`",
            ]
        )
        for p in live["probes"]:
            err = f" ({p['error']})" if p["error"] else ""
            lines.append(f"- `{p['path']}`: **{p['status']}** (HTTP {p['http_status']}, {p['duration_ms']}ms){err}")

    skipped = [c["name"] for c in bundle["checks"] if c["status"] == "skipped"]
    if skipped:
        lines.extend(["", "### 미실행 항목 (통과로 간주하지 않음)", f"- {', '.join(f'`{s}`' for s in skipped)}"])
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run verification checks and emit structured evidence.")
    parser.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    parser.add_argument("--base-ref", default="origin/main")
    parser.add_argument("--mode", choices=("quick", "full"), default="quick")
    parser.add_argument("--all-linters", action="store_true")
    parser.add_argument("--probe-url", default="", help="Optional live base URL for read-only surface probes.")
    parser.add_argument("--out", default="", help="Output directory outside the repository.")
    parser.add_argument("--files", nargs="*", default=None, help="Explicit changed files override (for testing).")
    args = parser.parse_args(argv)

    root = pathlib.Path(args.root).resolve()
    sha = git_output(root, "rev-parse", "--short", "HEAD") or "unknown"
    branch = git_output(root, "branch", "--show-current") or "detached"
    changed_files = args.files if args.files is not None else detect_changed_files(root, args.base_ref)
    domains = detect_changed_domains(changed_files)

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    out_dir = (
        pathlib.Path(args.out).resolve()
        if args.out
        else pathlib.Path(tempfile.gettempdir()) / "dev-agent-evidence" / f"{stamp}-{sha}"
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    plan = build_verification_plan(root, domains, mode=args.mode, include_all_linters=args.all_linters)
    checks = [run_step(root, step) for step in plan]
    live_probe = probe_live_surface(args.probe_url, out_dir) if args.probe_url else None

    any_failed = any(c["status"] == "failed" for c in checks) or (
        live_probe is not None and live_probe["status"] == "failed"
    )
    bundle = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "git_sha": sha,
        "branch": branch,
        "mode": args.mode,
        "changed_files": changed_files,
        "changed_domains": domains,
        "overall_status": "failed" if any_failed else "passed",
        "checks": checks,
        "live_probe": live_probe,
    }

    json_path = out_dir / "evidence.json"
    md_path = out_dir / "pr-evidence.md"
    json_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(bundle), encoding="utf-8")

    print(f"Evidence JSON: {json_path}")
    print(f"PR Markdown  : {md_path}")
    for c in checks:
        print(f"  [{c['status'].upper():7}] {c['name']} ({c['duration_ms']}ms)")
    if live_probe:
        print(f"  [{live_probe['status'].upper():7}] live-probe ({live_probe['base_url']})")
    return 1 if any_failed else 0


if __name__ == "__main__":
    sys.exit(main())
