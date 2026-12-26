"""Worker-side adapters. Only trusted provisioners supply ports and sessions."""

import asyncio
import json
import re
from collections.abc import Callable

from dev_agent.engines.qa.runner.qa_runner import Check, Engine, Observation, Verdict, Worker


def render_hurl(steps: list[dict], port: int) -> str:
    if type(port) is not int or not 1 <= port <= 65535 or not isinstance(steps, list) or not steps:
        raise ValueError("Invalid API target or empty plan")
    lines = []
    for step in steps:
        if set(step) - {"method", "path", "status", "json", "assertions"}:
            raise ValueError("Unsupported API field")
        method, path, status = step["method"], step["path"], step["status"]
        if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            raise ValueError("Unsupported method")
        if not re.fullmatch(r"/[a-zA-Z0-9_./-]*(?:\?[a-zA-Z0-9_=&.-]+)?", path) or (
            path.startswith("//") or ".." in path.split("/")
        ):
            raise ValueError("Expected a relative path")
        if type(status) is not int or not 100 <= status <= 599:
            raise ValueError("Invalid status")
        lines.append(f"{method} http://127.0.0.1:{port}{path}")
        if "json" in step:
            if not isinstance(step["json"], (dict, list)):
                raise ValueError("Expected JSON object or array")
            lines.extend(["Content-Type: application/json", _literal(step["json"])])
        lines.append(f"HTTP {status}")
        assertions = step.get("assertions", {})
        if not isinstance(assertions, dict):
            raise ValueError("Expected assertion map")
        if assertions:
            lines.append("[Asserts]")
        for key, value in assertions.items():
            if not re.fullmatch(r"\$(?:\.[A-Za-z_][A-Za-z_0-9]*|\[[0-9]+\])+", key):
                raise ValueError("Unsupported JSON path")
            if type(value) not in (bool, int, str):
                raise ValueError("Unsupported assertion value")
            lines.append(f'jsonpath "{key}" == {_literal(value)}')
        lines.append("")
    return "\n".join(lines)


def _literal(value):
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
    if "{{" in encoded:
        raise ValueError("Hurl interpolation is disabled")
    return encoded


async def hurl_batch(worker: Worker, checks: tuple[Check, ...], *, port: int):
    """Execute the frozen JSON plan carried by each approved check."""
    results = []
    for check in checks:
        try:
            results.append(await hurl_check(worker, check, port))
        except (ValueError, KeyError, TypeError, OSError):
            results.append(Observation(worker, check, Verdict.HOLD, "invalid or unavailable", ""))
    return tuple(results)


async def hurl_check(worker: Worker, check: Check, port: int) -> Observation:
    if worker.engine is not Engine.API or check.engine is not Engine.API:
        raise ValueError("Expected API worker and check")
    source = render_hurl(json.loads(check.expected), port).encode()
    process = await asyncio.create_subprocess_exec(
        "hurl", "--max-time", "15",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL, env={"PATH": "/usr/local/bin:/usr/bin:/bin"},
    )
    try:
        await process.communicate(source)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    code = process.returncode
    verdict = {0: Verdict.PASS, 4: Verdict.DEFECT}.get(code, Verdict.HOLD)
    return Observation(worker, check, verdict, f"exit={code}", f"hurl 8.1.0 exit={code}")


def browser_check(worker: Worker, check: Check, session, capture: Callable):
    """Run on the Playwright owner thread with an already isolated local-model session."""
    from webtestpilot import Step, WebTestPilot

    steps = json.loads(check.expected)
    if worker.engine is not Engine.BROWSER or check.engine is not Engine.BROWSER or not steps:
        raise ValueError("Expected browser worker, check and steps")
    plan = []
    for step in steps:
        if set(step) != {"condition", "action", "expectation"} or not all(
            isinstance(value, str) and value.strip() for value in step.values()
        ):
            raise ValueError("Incomplete browser step")
        plan.append(Step(**step))
    reports = []
    evidence = []
    for index, step in enumerate(plan):
        evidence.append(capture(session.page, index, "before"))
        try:
            WebTestPilot.run(session, [step], assertion=True, hooks=[reports.append])
        finally:
            evidence.append(capture(session.page, index, "after"))
        if not all(isinstance(ref, str) and ref.strip() for ref in evidence):
            raise ValueError("Missing screenshot reference")
        if reports:
            # A model report alone does not authorize automatic code changes.
            return Observation(worker, check, Verdict.HOLD, f"reported step {index}", json.dumps(evidence))
    return Observation(worker, check, Verdict.PASS, f"{len(plan)} steps", json.dumps(evidence))
