import asyncio
import unittest
from dataclasses import replace

from dev_agent.engines.qa.runner.qa_runner import Check, Engine, Observation, Run, Verdict, Worker, run_checks


RUN = Run("approval1", "plan1", "build1", "snapshot1", "attempt2")
UI = Check("R1", "restricted", Engine.BROWSER, "hidden")
API = Check("R1", "restricted", Engine.API, "denied")
BROWSER = Worker(RUN, Engine.BROWSER, "sandbox1")
HTTP = Worker(RUN, Engine.API, "sandbox2")


def start(execute, checks=(UI, API), workers=(BROWSER, HTTP), timeout=2):
    return run_checks(RUN, checks, frozenset({("R1", "restricted")}), workers,
                      execute, timeout=timeout)


class RunnerTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_dispatch_with_distinct_workers(self):
        barrier = asyncio.Barrier(2)

        async def execute(worker, batch):
            await barrier.wait()
            return (Observation(worker, batch[0], Verdict.PASS, batch[0].expected, "log"),)

        report = await start(execute)
        self.assertEqual(report.verdict, Verdict.PASS)
        self.assertEqual([o.worker for o in report.observations], [BROWSER, HTTP])

    async def test_reject_invalid_handoff_before_dispatch(self):
        async def unexpected(*args):
            raise AssertionError("unexpected dispatch")

        for checks, workers in [
            ((), ()), ((UI,), (BROWSER,)), ((API, API), (HTTP,)),
            ((UI, API), (BROWSER, replace(HTTP, environment=BROWSER.environment))),
            ((API,), (replace(HTTP, run=replace(RUN, seed="other")),)),
            ((replace(API, expected=" "),), (HTTP,)),
        ]:
            with self.assertRaises(ValueError):
                await start(unexpected, checks, workers)

    async def test_defect_survives_other_engine_failure(self):
        async def execute(worker, batch):
            if worker == BROWSER:
                raise RuntimeError("sensitive details")
            return (Observation(worker, API, Verdict.DEFECT, "allowed", "trace"),)

        report = await start(execute)
        self.assertEqual(report.verdict, Verdict.DEFECT)
        self.assertEqual(report.defects[0].check, API)
        self.assertEqual(report.holds, ((UI, "worker_error"),))

    async def test_incomplete_or_untrusted_evidence(self):
        ok = Observation(HTTP, API, Verdict.PASS, "denied", "trace")
        cases = [
            ((), "missing_result"), ((ok, ok), "duplicate_result"),
            ((replace(ok, evidence=" "),), "invalid_evidence"),
            ((replace(ok, verdict=Verdict.HOLD),), "inconclusive"),
            ((replace(ok, check=UI),), "foreign_result"),
        ]
        for field in ("attempt", "build", "plan", "approval"):
            stale = replace(HTTP, run=replace(RUN, **{field: "old"}))
            cases.append(((replace(ok, worker=stale),), "foreign_result"))
        for rows, reason in cases:
            async def execute(worker, batch):
                return rows

            report = await start(execute, (API,), (HTTP,))
            self.assertEqual(report.verdict, Verdict.HOLD)
            self.assertEqual(report.holds, ((API, reason),))

    async def test_timeout_and_missing_worker(self):
        async def execute(worker, batch):
            await asyncio.Event().wait()

        report = await start(execute, workers=(HTTP,), timeout=0.05)
        self.assertEqual(report.verdict, Verdict.HOLD)
        self.assertEqual(report.holds, ((UI, "missing_worker"), (API, "timeout")))
