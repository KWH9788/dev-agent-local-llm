"""Single frozen API step inside the dedicated loopback-only Hurl worker."""

import json
import re
import subprocess
import sys
import tempfile


def _canonical(value):
    return json.dumps(value, allow_nan=False, ensure_ascii=False, sort_keys=True)


def _literal(value):
    encoded = _canonical(value)
    if "{{" in encoded:
        raise ValueError("No templates")
    return encoded


def _request(step):
    method, path, status = step["method"], step["path"], step["status_code"]
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        raise ValueError("Method")
    if (
        not re.fullmatch(r"/[\w./-]*(?:\?[\w=&.-]+)?", path, re.ASCII)
        or path.startswith("//")
        or ".." in path.partition("?")[0].split("/")
    ):
        raise ValueError("Local paths only")
    if type(status) is not int or not 100 <= status <= 599:
        raise ValueError("Status")
    lines = [f"{method} http://127.0.0.1:8080{path}"]
    headers = step.get("headers", {})
    if not isinstance(headers, dict):
        raise ValueError("Headers")
    seen = set()
    for key, value in headers.items():
        if (
            not re.fullmatch(
                r"(?i:accept|authorization|content-type|cookie|x-[a-z0-9-]+)", key
            )
            or key.lower() in seen
            or not re.fullmatch(r"[a-zA-Z0-9 ./_+;=,:@*-]{1,4000}", value)
        ):
            raise ValueError("Unsupported header")
        seen.add(key.lower())
        lines.append(f"{key}: {value}")
    if "json" in step:
        if not isinstance(step["json"], (dict, list)):
            raise ValueError("JSON body")
        if "content-type" not in seen:
            lines.append("Content-Type: application/json")
        lines.append(_literal(step["json"]))
    lines.append(f"HTTP {status}")
    checks = []
    assertions = step.get("assertions", {})
    if not isinstance(assertions, dict):
        raise ValueError("Assertions")
    for key, value in assertions.items():
        if not re.fullmatch(r"\$(?:\.[a-zA-Z_][a-zA-Z_0-9]*|\[[0-9]+\])+", key) or type(
            value
        ) not in (bool, str, int):
            raise ValueError("Unsupported assertion")
        checks.append(f'jsonpath "{key}" == {_literal(value)}')
    if {"response_body", "response_format", "content_type"} & step.keys():
        mime, fmt, body = (
            step["content_type"],
            step["response_format"],
            step["response_body"],
        )
        if not re.fullmatch(r"[\w.+-]+/[\w.+-]+", mime, re.ASCII) or fmt not in (
            "json",
            "text",
        ):
            raise ValueError("Response contract")
        if fmt == "text" and not isinstance(body, str):
            raise ValueError("Expected text")
        pattern = "(?i)^" + re.escape(mime) + " *(;.*)?$"
        checks.append(f'header "Content-Type" matches {_literal(pattern)}')
    if not checks and status < 400 and status != 204:
        raise ValueError("Incomplete contract")
    if checks:
        lines.extend(["[Asserts]", *checks])
    return ("\n".join(lines) + "\n").encode()


def _assertion_evidence(step, diagnostics):
    # Never echo headers, error strings or assertion operands. Accept only a
    # single final response line, even if the server sent a provisional 100.
    diagnostics.seek(0)
    statuses = re.findall(
        rb"(?m)^< HTTP/[0-9.]+ ([2-5][0-9]{2})(?=[ \r\n]|$)",
        diagnostics.read(65536),
    )
    expected = step["status_code"]
    if len(statuses) != 1:
        return f"Hurl exit=4, expected HTTP {expected}, assertion mismatch (status unconfirmed)"
    actual = int(statuses[0])
    if actual != expected:
        return f"HTTP {actual}, expected HTTP {expected}, status mismatch"
    checks = []
    if step.get("assertions"):
        checks.append("JSONPath")
    if "content_type" in step:
        checks.append("Content-Type")
    return f"HTTP {actual}, {' or '.join(checks) or 'response'} assertion mismatch"


def _difference(expected, actual):
    # Refer only to positions in the approved contract, never raw names/values.
    path = "$"
    while True:
        if type(expected) is not type(actual):
            return f"{path} type {type(actual).__name__}, expected {type(expected).__name__}"
        if isinstance(expected, dict):
            keys = sorted(expected)
            for index, key in enumerate(keys, 1):
                if key not in actual:
                    return f"{path} missing sorted field #{index}"
            if len(actual) > len(expected):
                return f"{path} unexpected fields"
        elif isinstance(expected, list):
            if len(expected) != len(actual):
                return f"{path} length {len(actual)}, expected {len(expected)}"
            keys = range(len(expected))
        else:
            return f"{path} value mismatch"
        for index, key in enumerate(keys, 1):
            if _canonical(expected[key]) != _canonical(actual[key]):
                path += f"[{key}]" if isinstance(expected, list) else f".sorted#{index}"
                expected, actual = expected[key], actual[key]
                break
        else:
            return f"{path} value mismatch"


def run_http(step: dict) -> dict:
    try:
        source = _request(step)
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as diagnostics:
            result = subprocess.run(
                ["hurl", "--verbose", "--max-time", "15"],
                input=source,
                stdout=output,
                stderr=diagnostics,
                timeout=20,
                env={"PATH": "/usr/local/bin:/usr/bin:/bin"},
            )
            if result.returncode == 4:
                return {
                    "status": "failed",
                    "actual": _assertion_evidence(step, diagnostics),
                }
            if result.returncode:
                return {"status": "held", "actual": f"Hurl exit={result.returncode}, check incomplete"}
            if "response_body" in step:
                output.seek(0)
                raw = output.read(1_048_577)
                if len(raw) > 1_048_576:
                    return {
                        "status": "held",
                        "actual": "Response exceeds analysis limit",
                    }
                prefix = f"HTTP {step['status_code']}, {step['response_format']} body"
                try:
                    actual = raw.decode()
                    if step["response_format"] == "json":
                        actual = json.loads(actual)
                    expected = step["response_body"]
                    if _canonical(actual) != _canonical(expected):
                        return {"status": "failed", "actual": f"{prefix} {_difference(expected, actual)}"}
                except (UnicodeError, json.JSONDecodeError):
                    return {"status": "failed", "actual": f"{prefix} invalid encoding or syntax"}
        return {
            "status": "passed",
            "actual": f"HTTP {step['status_code']} assertions satisfied",
        }
    except (
        ValueError,
        KeyError,
        TypeError,
        RecursionError,
    ):
        return {"status": "held", "actual": "Unsupported request or response"}
    except subprocess.TimeoutExpired:
        return {"status": "held", "actual": "Hurl timeout"}
    except OSError:
        return {"status": "held", "actual": "Hurl worker unavailable"}


if __name__ == "__main__":
    try:
        step = json.load(sys.stdin)
    except (ValueError, RecursionError):
        step = None
    print(json.dumps(run_http(step)))
