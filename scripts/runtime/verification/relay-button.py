"""Exchange one observation and one candidate over a private Docker stdin pipe."""
import json
from pathlib import Path
import subprocess
import sys


def instruction(source, reference):
    requirement, scenario, step = reference.rsplit(":", 2)
    requirements = source["document"]["content"]["requirements"]
    match, = [r for r in requirements if r["id"] == requirement]
    if int(scenario) < 1 or int(step) < 1:
        raise ValueError("Expected one-based scenario and step numbers")
    text = match["scenarios"][int(scenario)-1]["steps"][int(step)-1]
    if not isinstance(text, str) or not text.strip() or len(text) > 4096:
        raise ValueError("Expected one document step")
    return text


def select(identity, step, buttons):
    snapshot = {**identity, "schema_version": 1, "complete": True, "elements": buttons}
    request = {"source": {"id": identity["generation_id"], "files_sha256": identity["files_sha256"]},
               "snapshot": snapshot, "step": step}
    command = ["docker", "compose", "-f", "config/compose/compose.yaml", "exec", "-T",
               "backend", "python", "-m", "dev_agent.engines.qa.verification.webtestpilot"]
    response = json.loads(subprocess.check_output(
        command, input=json.dumps(request).encode(), timeout=620))
    if response["generation_id"] != identity["generation_id"]:
        raise ValueError("Mismatched selection")
    return response["element_id"]


def main():
    probe, filename, reference = sys.argv[1:]
    source = json.loads(Path(filename).read_text(encoding="utf-8"))
    step = instruction(source, reference)
    identity = {"generation_id": source["id"], "files_sha256": source["files_sha256"]}
    with subprocess.Popen(["docker", "start", "-ai", probe], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as browser:
        message = json.loads(browser.stdout.readline(1_000_001))
        if "buttons" in message:
            selected = select(identity, step, message["buttons"])
            browser.stdin.write(json.dumps({"element_id": selected}).encode() + b"\n")
            browser.stdin.flush()
            message = json.loads(browser.stdout.readline(1_000_001))
        browser.stdin.close()
        if browser.wait(timeout=10):
            raise RuntimeError("Browser diagnostic failed")
    print(json.dumps({**identity, "step_ref": reference, **message["result"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
