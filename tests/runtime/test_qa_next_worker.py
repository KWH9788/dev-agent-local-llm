"""Exercise real lane scheduling and gate handling with isolated fake workers."""

from contextlib import contextmanager
from threading import Barrier
import unittest
from unittest.mock import patch

from qa_next_worker import work


class HostWorkerTests(unittest.TestCase):
    @patch("qa_next_worker.subprocess.run")
    def test_worker_enters_through_lifecycle_wiring(self, run):
        from qa_next_worker import command

        run.return_value.stdout = b"true"
        self.assertTrue(command("prepare", ticket="test"))
        self.assertEqual(run.call_args.args[0][-4:], [
            "-m", "dev_agent.wiring", "dev_agent.engines.qa.next.worker", "prepare"
        ])

    def setUp(self):
        self.plan = [
            {"id": "R:1:1", "engine": "browser", "expected": "The Save button is visible."},
            {"id": "R:1:2", "engine": "browser", "expected": "The Save button is visible."},
            {"id": "R:1:3", "engine": "browser", "expected": "The Save button is visible."},
            {"id": "R:2:1", "engine": "api"},
        ]
        self.status = "running"
        self.attempts = 0
        self.actions = []
        self.copies = []
        self.outcome = lambda build, step: ("passed", "ok")

    def invoke(self, op, **data):
        self.actions.append((op, data))
        if op == "state":
            return {"status": self.status}
        if op == "prepare":
            return dict(plan=self.plan, files={"app.py": "0"}, build="0")
        if op == "repair":
            if self.attempts == 3:
                return {"limit": True}
            self.attempts += 1
            build = str(self.attempts)
            return dict(build=build, files={"app.py": build})
        if op not in ("step", "finish", "hold"):
            raise AssertionError(op)
        return True

    @contextmanager
    def isolate(self, files, engine, *, infer):
        copy = dict(engine=engine, build=files["app.py"], steps=[], closed=False)
        self.copies.append(copy)

        def execute(step):
            if engine == "browser":
                self.assertEqual(step["predicate"]["scope"], "button")
            copy["steps"].append(step["id"])
            status, actual = self.outcome(copy["build"], step["id"])
            return dict(status=status, actual=actual)

        try:
            yield execute
        finally:
            copy["closed"] = True

    def perform(self):
        work(dict(id="run", token="lease"), self.invoke, self.isolate)
        self.assertTrue(all(copy["closed"] for copy in self.copies))
        self.assertTrue(all(args["token"] == "lease" for _, args in self.actions))

    def calls(self, op):
        return [args for name, args in self.actions if name == op]

    def test_replay_on_new_copy_then_recheck_both_engines_on_repair(self):
        barrier = Barrier(2, timeout=5)

        def outcome(build, step):
            if step.endswith(":1") and not any(
                item["build"] == build and item["step"] == step for item in self.calls("step")
            ):
                barrier.wait()
            if build == "0" and step == "R:1:2":
                return "failed", "missing"
            return "passed", "ok"

        self.outcome = outcome
        self.perform()
        self.assertEqual(len(self.calls("prepare")), 1)
        self.assertEqual([r["build"] for r in self.calls("repair")], ["0"])
        self.assertEqual([r["build"] for r in self.calls("finish")], ["1"])
        self.assertEqual(
            [c["steps"] for c in self.copies if c["engine"] == "browser"],
            [["R:1:1", "R:1:2"], ["R:1:1", "R:1:2"], ["R:1:1", "R:1:2", "R:1:3"]],
        )
        self.assertEqual([c["build"] for c in self.copies if c["engine"] == "api"], ["0", "1"])
        self.assertEqual(
            [r["step"] for r in self.calls("step") if r["repeat"]], ["R:1:1", "R:1:2"]
        )

    def test_conflicting_replay_is_not_repaired(self):
        results = iter([("failed", "one"), ("failed", "other")])
        self.outcome = lambda build, step: next(results) if step == "R:1:1" else ("passed", "ok")
        self.perform()
        self.assertEqual(len(self.calls("finish")), 1)
        self.assertFalse(self.calls("repair"))
        self.assertEqual(len(self.calls("step")), 3)

    def test_budget_exhaustion_finishes_without_fourth_repair(self):
        self.outcome = lambda build, step: ("failed", "missing")
        self.perform()
        self.assertEqual(self.attempts, 3)
        self.assertEqual([r["build"] for r in self.calls("repair")], ["0", "1", "2", "3"])
        self.assertEqual([r["build"] for r in self.calls("finish")], ["3"])
        self.assertEqual(len(self.copies), 16)

    def test_duplicate_repair_retries_without_replaying_unchanged_build(self):
        self.outcome = lambda build, step: ("failed", "bad")
        attempts = []
        def invoke(op, **data):
            if op == "repair":
                attempts.append(data["build"])
                return {"retry_revision": True} if len(attempts) == 1 else {"limit": True}
            return self.invoke(op, **data)
        work(dict(id="run", token="lease"), invoke, self.isolate)
        self.assertEqual(attempts, ["0", "0"])
        self.assertEqual(len(self.copies), 4)

    def test_held_step_stops_its_prefix_without_repair(self):
        self.outcome = lambda build, step: ("held", "incomplete")
        self.perform()
        self.assertEqual(len(self.calls("step")), 2)
        self.assertEqual(len(self.calls("finish")), 1)
        self.assertFalse(self.calls("repair"))

    def test_pause_then_stop_discards_in_flight_observation(self):
        self.plan = self.plan[:2]

        def pause(build, step):
            self.status = "paused"
            return "passed", "stale"

        self.outcome = pause
        with patch("qa_next_worker.time.sleep", side_effect=lambda _: setattr(self, "status", "stopped")):
            self.perform()
        self.assertEqual(len(self.copies), 1)
        self.assertEqual(self.copies[0]["steps"], ["R:1:1"])
        self.assertFalse(self.calls("step") or self.calls("repair") or self.calls("finish"))

    def test_failed_backend_command_names_operation_without_private_arguments(self):
        import subprocess
        def invoke(op, **data):
            if op == "prepare":
                raise subprocess.CalledProcessError(7, ["private"])
            return self.invoke(op, **data)
        work(dict(id="run", token="lease"), invoke, self.isolate)
        self.assertEqual(self.calls("hold")[0]["reason"], "backend prepare exit=7")

    def test_worker_crash_holds_without_leaking_error_details(self):
        def fail(build, step):
            raise RuntimeError("private text")

        self.outcome = fail
        self.perform()
        self.assertFalse(self.calls("finish") or self.calls("repair"))
        self.assertEqual(len(self.calls("hold")), 1)
        self.assertNotIn("private text", self.calls("hold")[0]["reason"])


class StabilityTests(unittest.TestCase):
    def test_failure_category_excludes_private_stderr(self):
        import subprocess
        from qa_next_worker import failure_summary
        error = subprocess.CalledProcessError(7, ["private"], stderr=b"Permission denied: private")
        assert failure_summary("prepare", error) == "prepare exit=7 (permission denied)"


    def test_preview_interrupt_requires_shutdown(self):
        import runpy
        import subprocess
        from pathlib import Path
        root = Path(__file__).resolve().parents[2] / "scripts/runtime/preview"
        import sys
        with patch.object(sys, "path", [str(root), *sys.path]):
            preview = runpy.run_path(str(root / "preview-worker.py"))
        def interrupt(*args):
            preview["stop"].set()
            raise subprocess.CalledProcessError(130, ["next"])
        with patch.dict(preview["work"].__globals__, cli=interrupt):
            preview["work"](None, None, None, None, None)
        preview["stop"].clear()
        with patch.dict(preview["work"].__globals__, cli=unittest.mock.Mock(
                side_effect=subprocess.CalledProcessError(130, ["next"]))):
            with unittest.TestCase().assertRaises(subprocess.CalledProcessError):
                preview["work"](None, None, None, None, None)
