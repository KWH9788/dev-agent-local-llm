"""Run on the trusted Docker host, never inside the API or generated app."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src/backend"))
from qa_sandbox import sandbox
from dev_agent.engines.qa.next.policy import prepare_predicates


# Allow one managed role transition (600s), then bounded inference and CLI overhead.
# Preparation can generate a plan up to three times or perform an execution repair.
COMMAND_TIMEOUT = {"infer": 940, "prepare": 1540, "repair": 1240}


def command(operation, **data):
    response = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            "config/compose/compose.yaml",
            "exec",
            "-T",
            "backend",
            "python",
            "-m",
            "dev_agent.wiring",
            "dev_agent.engines.qa.next.worker",
            operation,
        ],
        cwd=ROOT,
        input=json.dumps(data).encode(),
        stdout=subprocess.PIPE,
        check=True,
        timeout=COMMAND_TIMEOUT.get(operation, 720),
    )
    return json.loads(response.stdout)


def work(ticket, invoke=command, isolate=sandbox):
    def call(operation, **data):
        return invoke(operation, **ticket, **data)

    def gate():
        while True:
            status = call("state")["status"]
            if status == "running":
                return
            if status != "paused":
                raise InterruptedError()
            time.sleep(1)

    def infer(role, payload):
        gate()
        return call("infer", role=role, payload=payload)

    def perform(steps, repeat=False):
        gate()
        with isolate(files, steps[0]["engine"], infer=infer) as execute:
            for step in steps:
                gate()
                result = execute(step)
                gate()
                if not call(
                    "step", build=build, step=step["id"], repeat=repeat, **result
                ):
                    raise InterruptedError()
                if result["status"] != "passed":
                    return step["id"], result["status"], result["actual"]
        return None

    def lane(groups):
        confirmed = False
        for steps in groups:
            first = perform(steps)
            if first and first[1] == "failed":
                # Replay the same prefix on a fresh copy, never reuse mutated state.
                if perform(steps, True) == first:
                    confirmed = True
        return confirmed

    try:
        gate()
        initial = call("prepare")
        if initial and initial.get("execution_repair"):
            return
        groups = {"browser": {}, "api": {}}
        for step in prepare_predicates(initial["plan"], infer):
            groups[step["engine"]].setdefault(step["id"].rsplit(":", 1)[0], []).append(
                step
            )
        files, build = initial["files"], initial["build"]
        while True:
            with ThreadPoolExecutor(max_workers=2) as pool:
                confirmed = list(pool.map(lane, [v.values() for v in groups.values()]))
            gate()
            if not any(confirmed):
                break
            repair = call("repair", build=build)
            if repair.get("limit"):
                break
            files, build = repair["files"], repair["build"]
        gate()
        call("finish", build=build)
    except InterruptedError:
        return
    except Exception as exc:
        call("hold", reason="실행 중단 또는 증거 부족 (" + type(exc).__name__ + ")")


if __name__ == "__main__":
    while True:
        job = command("claim")
        if job:
            work(job)
        if "--once" in sys.argv:
            break
        time.sleep(3)
