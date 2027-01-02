import unittest
from unittest.mock import MagicMock, patch

from dev_agent.engines.qa.next import execution_repair as ex


class ExecutionRepairTests(unittest.TestCase):
    def setUp(self):
        self.source = dict(id="g", document_id="d", document_version=1,
                           document={"content": {}}, files={"x": "old"}, implementation={})
        self.first = dict(id="one", retry_of=None, generation_id="g", stage="tests",
                          exit_code=1, status="failed",
                          log="FAIL total\nRan 2 tests in 0.1s\nTest exit code: 1; evidence: /one\n")
        self.second = dict(self.first, id="two", retry_of="one",
                           log=self.first["log"].replace("0.1", "0.2").replace("/one", "/two"))
        self.row = dict(id="q", token="claim", status="running", execution_failure_id="two",
                        origin_hash=ex.origin_hash(self.source))

    def test_local_http_log_time_is_not_failure_identity(self):
        log = 'test_home ... 127.0.0.1 - - [02/Jan/2027 03:21:22] "GET / HTTP/1.1" 200 -\nFAIL missing header'
        original = dict(self.first, log=log)
        later = dict(self.second, log=log.replace("21:22", "22:15"))
        self.assertTrue(ex.reproduced(original, later))
        for a, b in (("200", "404"), ("GET /", "GET /other"), ("header", "title")):
            self.assertFalse(ex.reproduced(original, dict(later, log=later["log"].replace(a, b))))
        self.assertFalse(ex.reproduced(dict(original, log="FAIL [02/Jan/2027 03:21:22]"),
                                      dict(later, log="FAIL [02/Jan/2027 03:22:15]")))

    def test_reproduction_requires_identical_failure_on_same_files_and_stage(self):
        self.assertTrue(ex.reproduced(self.first, self.second))
        for changes in (dict(id="one"), dict(log=""), dict(exit_code=125), dict(stage="startup"),
                        dict(log="FAIL tax"), dict(generation_id="another"), dict(retry_of="older"),
                        dict(status="completed")):
            with self.subTest(changes=changes):
                self.assertFalse(ex.reproduced(self.first, dict(self.second, **changes)))
        self.assertFalse(ex.evidence(dict(self.first, log="Test exit code: 1; evidence: /one\n")))

    def test_initial_failure_only_repeats_execution_then_queues_confirmed_repair(self):
        db = MagicMock()
        with patch.object(ex, "latest", return_value=self.source):
            db.execute.return_value.fetchone.return_value = None
            ex.queue(db, self.first)
            self.assertIn("INSERT INTO execution_run", db.execute.call_args.args[0])
            db.execute.return_value.fetchone.side_effect = [None, self.first, None, self.first]
            ex.queue(db, self.second)
            self.assertEqual(db.execute.call_args.args[1][2], "queued")
            ex.queue(db, dict(self.second, log="unrelated"))
            self.assertEqual(db.execute.call_args.args[1][2], "held")

    def test_stopped_preflight_cannot_create_repair(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = {"status": "stopped"}
        with patch.object(ex, "latest", return_value=self.source):
            for run in (self.first, self.second):
                ex.queue(db, run)
                self.assertIn("SELECT status", db.execute.call_args.args[0])

    def test_attempt_limit_prevents_model_and_revision(self):
        db = MagicMock()
        db.execute.return_value.fetchone.side_effect = [self.second, self.first, None]
        with patch.object(ex.database, "acquire"), patch.object(ex, "latest", return_value=self.source), \
                patch.object(ex.code_model, "repair_artifact") as model:
            self.assertTrue(ex.repair(db, self.row, self.source)["execution_repair"])
            model.assert_not_called()
            self.assertIn("status='held'", db.execute.call_args.args[0])

    def test_invalid_generated_files_cannot_promote_or_escape_repair_limit(self):
        from dev_agent.platform.models.model import ModelError
        for attempt in (1, 3):
            db = MagicMock()
            db.execute.return_value.fetchone.side_effect = [self.second, self.first, {"attempts": attempt}]
            with patch.object(ex.database, "acquire"), patch.object(ex, "latest", return_value=self.source), \
                    patch.object(ex.code_model, "repair_artifact", side_effect=ModelError("invalid_generated_files")), \
                    patch("dev_agent.engines.qa.next.handoff.create_revision") as revision:
                outcome = ex.repair(db, self.row, self.source)
                self.assertEqual(outcome.get("retry_revision", False), attempt < 3)
                if attempt == 3:
                    self.assertTrue(outcome["held"])
                    self.assertIn("파일 검증", str(db.execute.call_args))
                revision.assert_not_called()

    def test_duplicate_execution_revision_consumes_budget_without_promotion(self):
        for attempt in (1, 3):
            db = MagicMock()
            db.execute.return_value.fetchone.side_effect = [self.second, self.first, {"attempts": attempt}]
            with patch.object(ex.database, "acquire"), patch.object(ex, "latest", return_value=self.source), \
                    patch.object(ex.code_model, "repair_artifact", return_value=(self.source["files"], {})), \
                    patch("dev_agent.engines.qa.next.handoff.create_revision") as revision:
                result = ex.repair(db, self.row, self.source)
                self.assertEqual(result.get("retry_revision", False), attempt < 3)
                if attempt == 3:
                    self.assertIn("status='held'", db.execute.call_args.args[0])
                revision.assert_not_called()

    def test_confirmed_failure_creates_revision_and_success_requeues_independent_qa(self):
        db = MagicMock()
        db.execute.return_value.fetchone.side_effect = [self.second, self.first, {"attempts": 1}, True]
        files = {"x": "new"}
        with patch.object(ex.database, "acquire"), patch.object(ex, "latest", return_value=self.source), \
                patch.object(ex.code_model, "repair_artifact", return_value=(files, {})) as model, \
                patch("dev_agent.engines.qa.next.handoff.create_revision", return_value="new") as revision:
            self.assertTrue(ex.repair(db, self.row, self.source)["execution_repair"])
            revision.assert_called_once_with(db, self.source, files)
            self.assertEqual(model.call_args.args[-1][0]["reproduction"], ["one", "two"])
            self.assertIn("status='failed'", db.execute.call_args.args[0])
            ex.after_success(db, {"generation_id": "new"})
            self.assertIn("INSERT INTO qa_next_run", db.execute.call_args.args[0])

    def test_static_host_only_changes_for_approved_server_behavior(self):
        from dev_agent.engines.qa.next.handoff import repair_implementation
        original = dict(interface="browser-static", runtime="python-3.12-stdlib", storage="localStorage")
        scenario = dict(steps=["Read public page"], expected="Title visible", kind="normal")
        source = dict(implementation=original, document={"content":{"requirements":[{"scenarios":[scenario]}]}})
        self.assertIs(repair_implementation(source), original)
        scenario.update(steps=["PATCH /records"], expected="HTTP 204")
        revised = repair_implementation(source)
        self.assertEqual(revised["interface"], "browser-ui")
        self.assertEqual(revised["runtime"], original["runtime"])
        self.assertEqual(revised["storage"], original["storage"])
        self.assertEqual(original["interface"], "browser-static")

    def test_server_transition_requires_application_and_preserves_tests(self):
        original = {"app.py": ex.code_model.static_host_source(), "test_app.py": "tests",
                    "README.md": "run", "static/index.html": "<main></main>"}
        server = dict(runtime="python-3.12-stdlib", interface="browser-ui", reason="API")
        with patch.object(ex.code_model, "request_json", return_value={
                "changes": {"app.py": ["server"], "test_app.py": ["updated tests"]}}) as request:
            files, _ = ex.code_model.repair_artifact({}, original, server, [], replace_static_host=True)
            self.assertEqual(files["app.py"], "server\n")
            self.assertEqual(files["test_app.py"], original["test_app.py"])
            self.assertNotIn("app.py", request.call_args.args[1]["files"])
            request.return_value = {"changes": {"test_app.py": ["tests only"]}}
            with self.assertRaises(ex.code_model.model.ModelError):
                ex.code_model.repair_artifact({}, original, server, [], replace_static_host=True)

    def test_damaged_fixed_plan_never_regenerates(self):
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = {"plan": [], "plan_hash": "changed"}
        with self.assertRaises(ValueError):
            ex.fixed_plan(db, self.source)
