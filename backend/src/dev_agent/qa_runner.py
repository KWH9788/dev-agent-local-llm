"""Dispatch required checks to provisioned workers. No delivery approval here."""

import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from math import isfinite


class Engine(StrEnum):
    BROWSER = "webtestpilot"
    API = "hurl"


class Verdict(StrEnum):
    PASS = "pass"
    DEFECT = "defect"
    HOLD = "hold"


@dataclass(frozen=True)
class Run:
    approval: str
    plan: str
    build: str
    seed: str
    attempt: str


@dataclass(frozen=True)
class Check:
    requirement: str
    scenario: str
    engine: Engine
    expected: str


@dataclass(frozen=True)
class Worker:
    run: Run
    engine: Engine
    environment: str


@dataclass(frozen=True)
class Observation:
    worker: Worker
    check: Check
    verdict: Verdict
    actual: str
    evidence: str


@dataclass(frozen=True)
class Report:
    run: Run
    observations: tuple[Observation, ...]
    holds: tuple[tuple[Check, str], ...]

    @property
    def defects(self):
        return tuple(o for o in self.observations if o.verdict is Verdict.DEFECT)

    @property
    def verdict(self):
        if self.defects:
            return Verdict.DEFECT
        if self.holds or not self.observations:
            return Verdict.HOLD
        return Verdict.PASS


Execute = Callable[[Worker, tuple[Check, ...]], Awaitable[tuple[Observation, ...]]]


def _present(*values):
    return all(isinstance(value, str) and value.strip() for value in values)


async def run_checks(
    run: Run,
    checks: tuple[Check, ...],
    # Approved (requirement, scenario) pairs requiring direct API access.
    permissions: frozenset[tuple[str, str]],
    workers: tuple[Worker, ...],
    execute: Execute,
    *,
    timeout: float,
) -> Report:
    """Reject invalid handoffs before dispatch. Preserve defects alongside holds."""
    if not _present(run.approval, run.plan, run.build, run.seed, run.attempt):
        raise ValueError("Missing run identity")
    if not isfinite(timeout) or timeout <= 0:
        raise ValueError("Invalid engine timeout")
    if not checks or any(
        not isinstance(c.engine, Engine) or not _present(c.requirement, c.scenario, c.expected)
        for c in checks
    ):
        raise ValueError("Incomplete check plan")
    keys = {(c.requirement, c.scenario, c.engine) for c in checks}
    if len(keys) != len(checks):
        raise ValueError("Duplicate check")
    if any((req, case, Engine.API) not in keys for req, case in permissions):
        raise ValueError("Missing direct permission check")
    if any(w.run != run or not isinstance(w.engine, Engine) or not _present(w.environment)
           for w in workers):
        raise ValueError("Worker identity mismatch")
    if len({w.environment.strip() for w in workers}) != len(workers):
        raise ValueError("Shared environment")
    by_engine = {w.engine: w for w in workers}
    if len(by_engine) != len(workers):
        raise ValueError("Duplicate worker")

    async def dispatch(engine):
        batch = tuple(c for c in checks if c.engine is engine)
        worker = by_engine.get(engine)
        if worker is None:
            return {c: "missing_worker" for c in batch}
        try:
            async with asyncio.timeout(timeout):
                rows = await execute(worker, batch)
            if not isinstance(rows, tuple) or any(
                not isinstance(o, Observation) or o.worker != worker or o.check not in batch
                for o in rows
            ):
                return {c: "foreign_result" for c in batch}
            counts = Counter(o.check for o in rows)
            results = {c: "missing_result" for c in batch}
            for row in rows:
                if counts[row.check] != 1:
                    results[row.check] = "duplicate_result"
                elif row.verdict is Verdict.HOLD:
                    results[row.check] = "inconclusive"
                elif (row.verdict is Verdict.PASS or row.verdict is Verdict.DEFECT) and _present(
                    row.actual, row.evidence
                ):
                    results[row.check] = row
                else:
                    results[row.check] = "invalid_evidence"
            return results
        except TimeoutError:
            return {c: "timeout" for c in batch}
        except Exception:
            # Worker errors can contain credentials. Cancellation still propagates.
            return {c: "worker_error" for c in batch}

    batches = await asyncio.gather(*(dispatch(e) for e in dict.fromkeys(c.engine for c in checks)))
    results = {c: value for batch in batches for c, value in batch.items()}
    return Report(
        run,
        tuple(results[c] for c in checks if isinstance(results[c], Observation)),
        tuple((c, results[c]) for c in checks if isinstance(results[c], str)),
    )
