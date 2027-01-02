"""Unit tests for the EVAL-001 dataset schema and automated benchmark runner."""

import importlib.util
import json
import pathlib
import re
import tempfile
import threading
import unittest
import unittest.mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
CASES_PATH = REPO_ROOT / "config/evals/eval-001-cases.json"


def load_runner():
    spec = importlib.util.spec_from_file_location(
        "eval_runner", REPO_ROOT / "scripts/eval/run-eval.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EvalRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runner = load_runner()

    def test_eval_001_dataset_covers_all_stages_and_splits_without_code_leaks(self):
        data = json.loads(CASES_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["spec"], "EVAL-001")
        cases = data["cases"]
        ids = [c["id"] for c in cases]
        self.assertEqual(len(ids), len(set(ids)))

        for stage in (1, 2, 3, 4):
            stage_cases = [c for c in cases if c["stage"] == stage]
            splits = {c["split"] for c in stage_cases}
            self.assertEqual(splits, {"dev", "eval"}, f"stage {stage} must have both dev and eval splits")

        # Natural-language briefs must never smuggle HTTP specs or test code (EVAL-001).
        for c in cases:
            text = c["brief"] + " " + c.get("clarification", "")
            self.assertNotIn("http_checks", text)
            self.assertNotIn("assertEqual", text)
            self.assertNotIn("schema_version", text)

    def test_runner_executes_full_flow_honest_denominators_and_regression_diff(self):
        state = {
            "next_project": 0,
            "activity": [],
            "overlap": False,
            "projects": {},
            "drafts": {},
            "generations": {},
            "gen_to_mode": {},
            "qa_runs": {},
            "mode_by_case": {
                "s1-counter": "qa_passed",
                "s1-timer": "qa_held",
                "s2-todo": "generation_failed",
                "s2-reading-log": "blocked_open_questions",
            },
        }

        class MockServer(BaseHTTPRequestHandler):
            def _json(self, code, payload):
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _read_body(self):
                length = int(self.headers.get("Content-Length", "0"))
                return json.loads(self.rfile.read(length).decode("utf-8")) if length else {}

            def do_GET(self):
                if self.path == "/api/qa-next/runs/activity":
                    pending = state["activity"]
                    return self._json(200, {"status": pending.pop(0) if pending else "idle"})
                if self.path == "/api/status":
                    return self._json(200, {"database": {"status": "ok"}, "api": {"status": "ok", "revision": "test-sha"}, "document_model": {"name": "mock-doc"}})
                if self.path == "/api/model-runtime":
                    return self._json(200, {"mode": "direct"})
                if self.path == "/api/qa-next/runs/config":
                    return self._json(200, {"active": True})
                m = re.fullmatch(r"/api/projects/(\d+)/requirements/([^/]+)", self.path)
                if m:
                    return self._json(200, state["drafts"][m.group(2)])
                m = re.fullmatch(r"/api/projects/(\d+)/requirements/([^/]+)/review", self.path)
                if m:
                    draft = state["drafts"][m.group(2)]
                    proj = state["projects"][int(m.group(1))]
                    blocked = proj["mode"] == "blocked_open_questions"
                    return self._json(
                        200,
                        {
                            "can_approve": not blocked,
                            "blockers": ["미정 질문 1건 남아 있음"] if blocked else [],
                            "version": draft["version"],
                        },
                    )
                m = re.fullmatch(r"/api/projects/(\d+)/generations/([^/]+)", self.path)
                if m:
                    return self._json(200, state["generations"][m.group(2)])
                m = re.fullmatch(r"/api/qa-next/runs/([^/]+)", self.path)
                if m:
                    return self._json(200, state["qa_runs"][m.group(1)])
                return self._json(404, {"detail": f"unknown GET {self.path}"})

            def do_POST(self):
                body = self._read_body()
                if self.path == "/api/projects":
                    if state["activity"]:
                        state["overlap"] = True
                    state["next_project"] += 1
                    pid = state["next_project"]
                    case_id = body["title"].split()[1]
                    state["projects"][pid] = {
                        "id": pid,
                        "case_id": case_id,
                        "mode": state["mode_by_case"][case_id],
                        "turns": 0,
                    }
                    return self._json(200, {"id": pid, "title": body["title"]})
                m = re.fullmatch(r"/api/projects/(\d+)/interview/turns", self.path)
                if m:
                    pid = int(m.group(1))
                    state["projects"][pid]["turns"] += 1
                    return self._json(200, {"status": "completed", "answer": "확인했습니다."})
                m = re.fullmatch(r"/api/projects/(\d+)/requirements", self.path)
                if m:
                    pid = int(m.group(1))
                    did = str(uuid4())
                    ver = state["projects"][pid]["turns"]
                    draft = {
                        "id": did,
                        "version": ver,
                        "status": "completed",
                        "content": {
                            "requirements": [
                                {"id": "REQ-001", "scenarios": [{"kind": "normal"}, {"kind": "exception"}]}
                            ]
                        },
                    }
                    state["drafts"][did] = draft
                    return self._json(200, draft)
                m = re.fullmatch(r"/api/projects/(\d+)/requirements/([^/]+)/approval", self.path)
                if m:
                    return self._json(200, {"document_id": m.group(2), "version": body["version"]})
                m = re.fullmatch(r"/api/projects/(\d+)/generations", self.path)
                if m:
                    pid = int(m.group(1))
                    gid = str(uuid4())
                    mode = state["projects"][pid]["mode"]
                    gen = {
                        "id": gid,
                        "document_id": body["document_id"], "version": body["version"],
                        "model": "mock-coder",
                        "status": "failed" if mode == "generation_failed" else "completed",
                        "error": "invalid_json_response" if mode == "generation_failed" else None,
                    }
                    state["generations"][gid] = gen
                    state["gen_to_mode"][gid] = mode
                    return self._json(200, gen)
                if self.path == "/api/qa-next/runs":
                    gid = body["generation_id"]
                    rid = str(uuid4())
                    mode = state["gen_to_mode"][gid]
                    row = {
                        "id": rid,
                        "status": "passed" if mode == "qa_passed" else "held",
                        "reason": "" if mode == "qa_passed" else "repair_limit",
                        "repairs": 0 if mode == "qa_passed" else 3,
                        "document_id": state["generations"][gid]["document_id"],
                        "version": state["generations"][gid]["version"],
                        "generation_id": gid, "steps": [{"status": "passed"}] if mode == "qa_passed" else [{"status": "failed"}],
                    }
                    if mode == "qa_held":
                        state["activity"] = ["busy", "busy", "idle"]
                    state["qa_runs"][rid] = row
                    return self._json(200, row)
                return self._json(404, {"detail": f"unknown POST {self.path}"})

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), MockServer)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                out1 = pathlib.Path(td) / "run1"
                rc = self.runner.main(
                    [
                        "--base-url",
                        f"http://127.0.0.1:{port}",
                        "--stages",
                        "1,2",
                        "--poll-interval",
                        "0.01",
                        "--timeout",
                        "5",
                        "--out",
                        str(out1),
                    ]
                )
                self.assertEqual(rc, 0)
                report1 = json.loads((out1 / "eval-report.json").read_text(encoding="utf-8"))
                self.assertTrue((out1 / "eval-report.md").is_file())
                # Honest denominator: 1 passed out of 4 total (25.0%), 1 out of 2 QA-executed (50.0%)
                self.assertFalse(state["overlap"], "Next project started during automatic repair")
                self.assertEqual(report1["summary"]["total_cases"], 4)
                self.assertEqual(report1["summary"]["qa_executed"], 2)
                self.assertEqual(report1["summary"]["passed"], 1)
                self.assertEqual(report1["summary"]["held"], 1)
                self.assertEqual(report1["summary"]["pre_qa_blocked_or_failed"], 2)
                self.assertEqual(report1["summary"]["pass_rate_over_total"], 0.25)
                self.assertEqual(report1["summary"]["pass_rate_over_executed"], 0.5)
                self.assertEqual(report1["summary"]["total_repair_attempts"], 3)

                blocked = report1["results"][-1]
                self.assertEqual(blocked["approved_scenarios"], 0)
                self.assertEqual(blocked["draft_scenarios"], 2)
                self.assertEqual(report1["summary"]["reached"]["approved"], 3)
                self.assertEqual(report1["summary"]["reached"]["generated"], 2)
                self.assertEqual(report1["summary"]["reached"]["qa_steps"], 2)

                # Regression check: compare current run where s1-counter regressed against baseline where it passed
                baseline = json.loads(json.dumps(report1))
                regressed_run = json.loads(json.dumps(report1))
                regressed_run["results"][0]["outcome"] = "qa_failed"
                regressed_run["summary"] = self.runner.summarize_results(regressed_run["results"])
                comp = self.runner.compare_reports(regressed_run, baseline)
                self.assertEqual(comp["regressed"], ["s1-counter"])
                self.assertEqual(comp["pass_rate_delta"], -0.25)

                # A blocked handoff preserves the original verdict and the entire denominator.
                out2 = pathlib.Path(td) / "blocked"
                state["activity"] = []
                with unittest.mock.patch.object(self.runner, "wait_for_idle",
                                                side_effect=[None, None, TimeoutError("still busy")]):
                    rc = self.runner.main(["--base-url", f"http://127.0.0.1:{port}",
                                           "--stages", "1,2", "--out", str(out2)])
                self.assertEqual(rc, 2)
                interrupted = json.loads((out2 / "eval-report.json").read_text(encoding="utf-8"))
                self.assertEqual([r["outcome"] for r in interrupted["results"]],
                                 ["qa_passed", "qa_held", "skipped", "skipped"])
                self.assertEqual(interrupted["summary"]["total_cases"], 4)
        finally:
            server.shutdown()
            server.server_close()

    def test_missing_or_duplicate_cases_are_not_comparable(self):
        rows = [dict(id=i, stage=1, stage_name="UI", split="dev", outcome="qa_passed") for i in ("a", "b")]
        base = dict(results=rows, summary=self.runner.summarize_results(rows))
        for current in [rows[:1], rows + rows[:1], [rows[0], dict(rows[1], split="eval")]]:
            with self.subTest(current=current), self.assertRaises(ValueError):
                self.runner.compare_reports(dict(base, results=current), base)

    def test_progress_before_pass(self):
        row = dict(id="x", stage=1, stage_name="UI", split="dev", outcome="blocked_open_questions")
        later = dict(row, outcome="qa_held")
        def report(item):
            return dict(results=[item], summary=self.runner.summarize_results([item]))
        self.assertEqual(self.runner.compare_reports(report(later), report(row))["improved"], ["x"])
        self.assertEqual(self.runner.compare_reports(report(row), report(later))["regressed"], ["x"])

    def test_approval_must_match(self):
        for response in [{}, {"document_id": "x", "version": 3}]:
            with self.assertRaises(ValueError):
                self.runner.check_approval({"id": "x", "version": 2}, response)

    def test_invalid_repair_counts_are_not_zero(self):
        for value in [None, -1, True, [], "1"]:
            with self.assertRaises(ValueError):
                self.runner.repair_count({"repairs": value}, True)
        self.assertEqual(self.runner.repair_count({"repairs": [{}, {}]}, False), 2)

    def test_no_steps_and_unknown_repairs(self):
        item = dict(id="a", stage=1, stage_name="UI", outcome="qa_held",
                    milestones=["qa_requested"], repair_attempts=None)
        summary = self.runner.summarize_results([item])
        self.assertEqual(summary["qa_executed"], 0)
        self.assertEqual(summary["pre_qa_blocked_or_failed"], 0)
        self.assertIsNone(summary["pass_rate_over_executed"])
        self.assertIsNone(summary["total_repair_attempts"])

    def test_host_rejects_bad_settings(self):
        from unittest.mock import Mock
        app = Mock()
        app.request.side_effect = [{"database": {"status": "ok"}, "api": {"status": "ok", "revision": "abc"}},
                                   {"mode": "automatic", "status": "unavailable"}, {"active": True}]
        with self.assertRaises(ValueError):
            self.runner.capture_environment(app)
        with self.assertRaisesRegex(ValueError, "MODEL_MANAGER_URL"):
            self.runner.validate_host_config({"MODEL_MANAGER_URL": "http://127.0.0.1:8002"})

    def test_no_silent_legacy_fallback(self):
        from unittest.mock import Mock
        app = Mock()
        app.request.side_effect = [{"database": {"status": "ok"}, "api": {"status": "ok", "revision": "abc"}}, {"mode": "direct"}, {}]
        with self.assertRaises(ValueError):
            self.runner.capture_environment(app)

    def test_preview_checks_require_independent_observations(self):
        rows = [{"id": "a", "expected": "X", "observed": "X", "action_performed": False},
                {"id": "b", "expected": "Y", "observed": "Z", "action_performed": True},
                {"id": "c", "expected": "Y", "observed": "Y", "action_performed": True}]
        self.assertEqual(self.runner.preview_results(rows), {"a": "blocked", "b": "failed", "c": "passed"})
        with self.assertRaises(ValueError):
            self.runner.preview_results([rows[0], rows[0]])

    def test_opt_in_timing_records_no_payload(self):
        import runpy
        from unittest.mock import patch
        timer = runpy.run_path(str(REPO_ROOT / "src/backend/dev_agent/platform/models/timing.py"))
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "events"
            with patch.dict(timer["measure"].__wrapped__.__globals__, {"EVENTS": path}):
                with timer["measure"]("prepare", "code"):
                    pass
                self.assertFalse(path.exists())
                path.touch()
                with timer["measure"]("prepare", "document"):
                    pass
                with self.assertRaisesRegex(ValueError, "private"):
                    with timer["measure"]("inference_http", "document"):
                        raise ValueError("private")
                rows = [json.loads(line) for line in path.read_text().splitlines()]
                self.assertEqual([r["success"] for r in rows], [True, False])
                self.assertNotIn("private", path.read_text())
                self.assertEqual([r["phase"] for r in rows], ["prepare", "inference_http"])

    def test_archive_restore_checks_document_and_approval(self):
        draft = dict(id="d", project_id=1, version=2, status="completed",
                     content={"requirements": [{"scenarios": [{"kind": "normal"}]}]})
        row = dict(id="a", document_id="d", project_id=1, document_version=2,
                   outcome="blocked_open_questions", approved_scenarios=1)
        trace = dict(drafts=[draft], approvals=[], generations=[])
        fixed = self.runner.restore_case(row, trace)
        self.assertEqual((fixed["draft_scenarios"], fixed["approved_scenarios"]), (1, 0))
        self.assertEqual(row["approved_scenarios"], 1)
        with self.assertRaises(ValueError):
            self.runner.restore_case(dict(row, document_version=3), trace)
        with self.assertRaises(ValueError):
            self.runner.restore_case(row, dict(trace, approvals=[dict(document_id="d", version=2)]))

    def test_host_checks_source_modes_and_images(self):
        import sys
        from unittest.mock import patch, Mock
        env = {"MODEL_MANAGER_TOKEN": "t" * 32, "QA_NEXT_ACTIVE": "1"}
        for key in ("DOCUMENT_MODEL", "CODE_MODEL", "MODEL_MANAGER"):
            env[key + "_URL"] = "http://127.0.0.1:8000/v1"
            env[key + "_ALLOWED_IP"] = "127.0.0.1"
        backend = {"environment": env, "build": {"args": {"APP_REVISION": "abc"}}}
        config = json.dumps({"services": {"backend": backend}})
        with tempfile.TemporaryDirectory() as tmp, patch("subprocess.check_output", return_value=config), \
                patch("subprocess.run", return_value=Mock(returncode=0)) as inspect:
            root = pathlib.Path(tmp)
            (root / "config/qa").mkdir(parents=True)
            source = root / "src/backend/module.py"
            source.parent.mkdir(parents=True)
            source.touch()
            source.chmod(0o644)
            for name in ("Browser", "Hurl"):
                (root / f"config/qa/Next{name}.Dockerfile").write_text("COPY src/backend/module.py /app/")
            self.assertEqual(self.runner.host_preflight(root)[1], "abc")
            self.assertEqual(inspect.call_count, 2)
            inspect.return_value.returncode = 1
            with self.assertRaisesRegex(ValueError, "Build"):
                self.runner.host_preflight(root)
            if sys.platform != "win32":
                source.chmod(0o600)
                with self.assertRaisesRegex(ValueError, "unreadable"):
                    self.runner.host_preflight(root)

    def test_followup_counts_revision_once_and_uses_final_evidence(self):
        from unittest.mock import Mock
        client = Mock()
        row = dict(generation_id="a", qa_run_id="first", document_id="doc", document_version=1,
                   outcome="qa_held", milestones=["qa_requested"], repair_attempts=0)
        root = dict(id="first", generation_id="a", document_id="doc", version=1, preflight_id="check",
                    repairs=0, status="held", steps=[])
        fix = dict(root, id="fix", preflight_id=None, retry_of="check", execution_failure_id="fail",
                   result_generation_id="b", status="failed", repairs=1)
        final = dict(root, id="end", generation_id="b", preflight_id=None, status="passed",
                     result_generation_id="b", steps=[{"status": "passed"}])
        client.request.side_effect = [[fix, root], [final, fix]]
        self.runner.follow_repairs(client, row)
        self.assertEqual((row["repair_attempts"], row["outcome"]), (1, "qa_passed"))
        self.assertIn("qa_steps", row["milestones"])
        self.assertEqual(row["qa_run_id"], "first")
        self.assertEqual(row["final_qa_run_id"], "end")
        for invalid in ([dict(final, version=2)], [dict(final, steps=[])], [final, final],
                        [dict(fix, generation_id="b", result_generation_id="a")]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                client.request.side_effect = [[root, fix], invalid]
                self.runner.follow_repairs(client, dict(row))

    def test_settlement_failure_stops_batch_before_next_project(self):
        from unittest.mock import Mock, patch
        cases = self.runner.load_cases(CASES_PATH, stages={1}, split="all", case_ids=None)
        for status in ("busy", "unknown", None):
            client = Mock()
            client.request.return_value = {"status": status}
            with self.subTest(status=status), patch.object(self.runner, "run_case", return_value={
                "outcome": "qa_held", "stage_latencies_ms": {}, "total_duration_ms": 1,
                "stage": 1, "stage_name": "test", "milestones": ["qa_requested"],
            }) as run:
                rows = self.runner.run_batch(client, cases, [], qa_next_active=True, poll_interval=0, stage_timeout=0)
                run.assert_called_once()
                self.assertIn("settlement_error", rows[0])
                self.assertEqual(rows[1]["outcome"], "skipped")
                summary = self.runner.summarize_results(rows)
                self.assertEqual((summary["skipped"], summary["settlement_errors"]), (1, 1))

    def test_case_timing_window(self):
        from unittest.mock import patch
        event = '{"phase":"inference_http","duration_ms":25,"success":true,"role":"code"}'
        with patch.object(self.runner, "run_case", return_value={}), patch("subprocess.run"), \
                patch("subprocess.check_output", return_value=event):
            result = self.runner.measured_case(None, {}, ["docker", "compose"])
            self.assertEqual(result["model_timing"]["inference_http_ms"], 25)

class StabilityTests(unittest.TestCase):
    def test_replay_keeps_first_blocker_separate_from_repair(self):
        runner = load_runner()
        row = {"reason": "동일한 수정안", "milestones": ["qa_steps"]}
        steps = [{"status": "held", "actual": "unsupported predicate"}]
        assert runner.blocker(row, steps) == "predicate"
        assert runner.blocker(row, []) == "repair"
