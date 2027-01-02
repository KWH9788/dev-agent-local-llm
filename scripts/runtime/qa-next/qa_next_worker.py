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
        stderr=subprocess.PIPE,
        check=True,
        timeout=COMMAND_TIMEOUT.get(operation, 720),
    )
    return json.loads(response.stdout)


def failure_summary(stage, exc):
    stderr = str(exc.stderr or "").lower()
    category = next((item for item in (
        "permission denied", "no such file", "no space left", "connection refused",
        "out of memory", "not running", "timed out",
    ) if item in stderr), None)
    return f"{stage} exit={exc.returncode}" + (f" ({category})" if category else "")


class WorkerFailure(RuntimeError):
    pass


def work(ticket, invoke=command, isolate=sandbox):
    def call(operation, **data):
        try:
            return invoke(operation, **ticket, **data)
        except subprocess.CalledProcessError as exc:
            raise WorkerFailure(failure_summary(f"backend {operation}", exc)) from exc

    def gate():
        while True:
            status = call("state")["status"]
            if status == "running":
                return
            if status != "paused":
                raise InterruptedError()
            time.sleep(1)

    def request_build(operation, **data):
        for _ in range(3):
            gate()
            result = call(operation, **data)
            if not result.get("retry_revision"):
                return result
        raise ValueError("repair budget mismatch")

    def infer(role, payload):
        gate()
        result = call("infer", role=role, payload=payload)
        if "inference_error" in result:
            raise WorkerFailure(f"{role}: {result['inference_error']}")
        return result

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
        initial = request_build("prepare")
        if initial.get("execution_repair") or initial.get("held"):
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
            repair = request_build("repair", build=build)
            if repair.get("held"):
                return
            if repair.get("limit"):
                break
            files, build = repair["files"], repair["build"]
        gate()
        call("finish", build=build)
    except InterruptedError:
        return
    except WorkerFailure as exc:
        call("hold", reason=str(exc))
    except subprocess.CalledProcessError as exc:
        call("hold", reason=failure_summary("격리 실행 실패", exc))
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
