import json
import os
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError

from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.platform.models import model
from dev_agent.engines.requirements.specification import service as requirements
from dev_agent.main import connect, wiring


class ModelHandler(BaseHTTPRequestHandler):
    mode = "ok"
    requests = []

    def do_GET(self):
        if self.mode == "failure":
            self.send_error(503)
            return
        if self.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/other")
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        if self.path == "/v1/models":
            data = {"data": [{"id": "other" if self.mode == "wrong-model" else model.MODEL}]}
            self.wfile.write(b"{" if self.mode == "malformed" else json.dumps(data).encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.requests.append(body)
        if self.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/customer-data")
            self.end_headers()
            return
        if self.mode == "failure":
            self.send_error(503, "private-upstream-secret")
            return
        result = {"model": model.MODEL if self.mode not in ("wrong-model", "wrong-model-truncated") else "other",
                  "choices": [{"message": {"content": "누가 사용할 앱인가요?"},
                               "finish_reason": "length" if self.mode in ("truncated", "wrong-model-truncated") else "stop"}]}
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())

    def log_message(self, *args):
        pass


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), ModelHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        ModelHandler.mode = "ok"
        ModelHandler.requests = []
        self.env = patch.dict(os.environ, {
            "DOCUMENT_MODEL_URL": f"http://127.0.0.1:{self.server.server_port}/v1",
            "DOCUMENT_MODEL_ALLOWED_IP": "127.0.0.1",
            "http_proxy": "http://127.0.0.1:1", "HTTP_PROXY": "http://127.0.0.1:1",
        })
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_actual_http_and_fixed_model_without_proxy(self):
        self.assertIn("누가", model.generate([{"role": "user", "content": "업무 앱"}]))
        body = ModelHandler.requests[0]
        self.assertEqual(body["model"], model.MODEL)
        self.assertEqual(body["messages"][0]["role"], "system")
        self.assertIn("미정", body["messages"][0]["content"])
        self.assertEqual(body["max_tokens"], 2048)
        self.assertNotIn("response_format", body)

    def test_document_options_keep_fixed_model_and_local_transport(self):
        schema = {"type": "object", "additionalProperties": False}
        model.generate([], prompt="초안 검증", max_tokens=4096, schema=schema)
        self.assertEqual(ModelHandler.requests[0]["response_format"]["json_schema"]["schema"], schema)
        body = ModelHandler.requests[0]
        self.assertEqual(body["model"], model.MODEL)
        self.assertEqual(body["max_tokens"], 4096)
        self.assertEqual(body["messages"], [{"role": "system", "content": "초안 검증"}])

    def test_failure_redirect_wrong_model_and_truncation_are_not_success(self):
        for mode, error in (("failure", "unavailable"), ("redirect", "unavailable"),
                            ("wrong-model", "unavailable"), ("truncated", "response_truncated"),
                            ("wrong-model-truncated", "unavailable")):
            with self.subTest(mode=mode):
                ModelHandler.mode = mode
                with self.assertRaisesRegex(model.ModelError, f"^{error}$"):
                    model.generate([])
        self.assertEqual(len(ModelHandler.requests), 5)  # No retry or fallback.

    def test_nonapproved_addresses_rejected_before_network(self):
        for url in ("https://api.openai.com:443/v1", "http://8.8.8.8:80/v1",
                    "http://127.0.0.2:80/v1", "http://user:secret@127.0.0.1:80/v1",
                    "http://127.0.0.1:80/v1?x=y", "http://localhost:80/v1",
                    "http://127.0.0.1:80/other", ""):
            with self.subTest(url=url), patch.dict(os.environ, {"DOCUMENT_MODEL_URL": url}):
                with patch("urllib.request.build_opener") as network:
                    with self.assertRaises(model.ModelError):
                        model.generate([])
                    network.assert_not_called()

    def test_timeout_is_a_failure_without_retry(self):
        for error in (TimeoutError("private secret"), urllib.error.URLError(TimeoutError("private secret"))):
            with patch("urllib.request.OpenerDirector.open", side_effect=error) as network:
                with self.assertRaisesRegex(model.ModelError, "^timeout$"):
                    model.generate([])
                network.assert_called_once()

    def test_connection_refusal_is_reported_without_retry(self):
        error = urllib.error.URLError(ConnectionRefusedError("private upstream"))
        with patch("urllib.request.OpenerDirector.open", side_effect=error) as network:
            with self.assertRaisesRegex(model.ModelError, "^unavailable$"):
                model.generate([])
            network.assert_called_once()

    def test_probe_checks_health_and_model_without_generation(self):
        self.assertEqual(model.probe(), "available")
        for mode, expected in (("failure", "unavailable"), ("redirect", "unavailable"),
                               ("wrong-model", "model_mismatch"), ("malformed", "unavailable")):
            with self.subTest(mode=mode):
                ModelHandler.mode = mode
                self.assertEqual(model.probe(), expected)
        self.assertEqual(ModelHandler.requests, [])

    def test_probe_unconfigured_and_disallowed_do_not_call_network(self):
        with patch("urllib.request.build_opener") as network:
            with patch.dict(os.environ, {"DOCUMENT_MODEL_URL": ""}):
                self.assertEqual(model.probe(), "not_configured")
            with patch.dict(os.environ, {"DOCUMENT_MODEL_URL": "https://external.example:443/v1"}):
                self.assertEqual(model.probe(), "invalid_configuration")
            network.assert_not_called()


class InterviewTests(unittest.TestCase):
    def setUp(self):
        wiring.initialize(connect)
        with connect() as db:
            db.execute("TRUNCATE requirement_approval, requirement_draft, interview_turn, interview_project RESTART IDENTITY CASCADE")

        self.project_id = interview.create_project(interview.ProjectInput(request_id=uuid4(), title='기존 프로젝트'))['id']

    def data(self, content="팀 업무 앱", request_id=None):
        return interview.TurnInput(request_id=request_id or uuid4(), content=content)

    def test_retention_failure_preserves_project_and_releases_writer(self):
        with patch.object(wiring.projects.retention, "check_project_delete",
                          side_effect=HTTPException(409, "retained")), \
                patch.object(wiring.storage, "delete_project_generations") as delete:
            with self.assertRaises(HTTPException) as failure:
                interview.delete_project(self.project_id, interview.DeleteInput(title="기존 프로젝트"))
            self.assertEqual(failure.exception.detail, "retained")
            delete.assert_not_called()
        self.assertEqual(interview.history(self.project_id)["turns"], [])
        with wiring.database.connection() as db:
            wiring.database.acquire(db)

    def test_persist_reopen_idempotency_and_context(self):
        first = self.data()
        with patch.object(model, "generate", return_value="누가 사용하나요?") as generate:
            saved = interview.send_turn(self.project_id, first)
            self.assertEqual(saved["status"], "completed")
            self.assertEqual(interview.send_turn(self.project_id, first)["sequence"], saved["sequence"])
            generate.assert_called_once()
        with patch.object(model, "generate", return_value="어떤 업무인가요?") as generate:
            interview.send_turn(self.project_id, self.data("우리 팀입니다"))
            self.assertEqual([m["role"] for m in generate.call_args.args[0]], ["user", "assistant", "user"])
        reopened = interview.history(self.project_id)
        self.assertEqual(len(reopened["turns"]), 2)
        self.assertEqual(reopened["turns"][0]["content"], first.content)
        with self.assertRaises(HTTPException) as error:
            interview.send_turn(self.project_id, self.data("다른 질문", first.request_id))
        self.assertEqual(error.exception.status_code, 409)

    def test_failures_preserved_and_excluded_from_next_context(self):
        with patch.object(model, "generate", side_effect=model.ModelError("unavailable")):
            saved = interview.send_turn(self.project_id, self.data())
        self.assertEqual(saved["status"], "failed")
        self.assertIsNone(saved["answer"])
        self.assertEqual(interview.history(self.project_id)["turns"][0]["content"], "팀 업무 앱")
        with patch.object(model, "generate", return_value="질문") as generate:
            interview.send_turn(self.project_id, self.data("다시 질문"))
            self.assertEqual(len(generate.call_args.args[0]), 1)

    def test_truncated_reply_is_preserved_as_failure_without_answer_or_replay(self):
        data = self.data("여러 업무 규칙을 정리해 주세요")
        with patch.object(model, "generate", side_effect=model.ModelError("response_truncated")) as generate:
            saved = interview.send_turn(self.project_id, data)
            replay = interview.send_turn(self.project_id, data)
            generate.assert_called_once()
        self.assertEqual((saved["status"], saved["error"], saved["answer"]),
                         ("failed", "response_truncated", None))
        self.assertEqual(saved["content"], data.content)
        self.assertEqual(replay, saved)
        reopened = interview.history(self.project_id)["turns"][0]
        self.assertEqual((reopened["error"], reopened["answer"]), ("response_truncated", None))

    def test_pending_visible_and_concurrent_request_blocked(self):
        started, finish = threading.Event(), threading.Event()
        results = []

        def delayed(messages):
            started.set()
            if not finish.wait(10):
                raise AssertionError("test timed out")
            return "응답"

        with patch.object(model, "generate", side_effect=delayed):
            worker = threading.Thread(target=lambda: results.append(interview.send_turn(self.project_id, self.data())))
            worker.start()
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(interview.history(self.project_id)["turns"][0]["status"], "pending")
                with self.assertRaises(HTTPException) as error:
                    requirements.generate_draft(self.project_id, requirements.GenerateInput(request_id=uuid4()))
                self.assertEqual(error.exception.status_code, 409)
                with self.assertRaises(HTTPException) as error:
                    interview.send_turn(self.project_id, self.data())
                self.assertEqual(error.exception.status_code, 409)
                with self.assertRaises(HTTPException) as error:
                    interview.delete_project(self.project_id, interview.DeleteInput(title="기존 프로젝트"))
                self.assertEqual(error.exception.status_code, 409)
                with self.assertRaises(HTTPException) as error:
                    interview.create_project(interview.ProjectInput(request_id=uuid4(), title="다른 프로젝트"))
                self.assertEqual(error.exception.status_code, 409)
            finally:
                finish.set()
                worker.join(10)
        self.assertEqual(results[0]["status"], "completed")

    def test_abandoned_request_recovered_without_regeneration(self):
        data = self.data()
        with connect() as db:
            db.execute("""INSERT INTO interview_turn(request_id, project_id, content, status, model)
                VALUES (%s, %s, %s, 'pending', %s)""", (data.request_id, self.project_id, data.content, model.MODEL))
        turn = interview.history(self.project_id)["turns"][0]
        self.assertEqual((turn["status"], turn["error"]), ("failed", "interrupted"))
        with patch.object(model, "generate") as generate:
            self.assertEqual(interview.send_turn(self.project_id, data)["status"], "failed")
            generate.assert_not_called()

    def test_project_creation_is_idempotent_and_validated(self):
        data = interview.ProjectInput(request_id=uuid4(), title="새 프로젝트")
        created = interview.create_project(data)
        self.assertEqual(interview.create_project(data)["id"], created["id"])
        self.assertEqual(interview.history(created["id"])["turns"], [])
        self.assertEqual(len(interview.projects()["projects"]), 2)
        with self.assertRaises(HTTPException) as error:
            interview.create_project(interview.ProjectInput(request_id=data.request_id, title="다른 이름"))
        self.assertEqual(error.exception.status_code, 409)
        for title in (" ", "x" * 101):
            with self.assertRaises(ValidationError):
                interview.ProjectInput(request_id=uuid4(), title=title)

    def test_project_history_and_model_context_are_isolated(self):
        other = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="별도 프로젝트"))["id"]
        first = self.data("기존 프로젝트 비공개 규칙")
        with patch.object(model, "generate", return_value="기존 답변"):
            interview.send_turn(self.project_id, first)
        self.assertEqual(interview.history(other)["turns"], [])
        with patch.object(model, "generate", return_value="새 답변") as generate:
            interview.send_turn(other, self.data("새 프로젝트 질문"))
            self.assertEqual(generate.call_args.args[0], [{"role": "user", "content": "새 프로젝트 질문"}])
            with self.assertRaises(HTTPException) as error:
                interview.send_turn(other, first)
            self.assertEqual(error.exception.status_code, 409)
            generate.assert_called_once()
        self.assertEqual(interview.projects()["projects"][0]["turn_count"], 1)
        self.assertEqual(len(interview.history(self.project_id)["turns"]), 1)

    def test_delete_requires_confirmation_and_only_removes_target(self):
        other = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="보존할 프로젝트"))["id"]
        with patch.object(model, "generate", return_value="응답"):
            interview.send_turn(self.project_id, self.data())
            interview.send_turn(other, self.data())
        with self.assertRaises(HTTPException) as error:
            interview.delete_project(self.project_id, interview.DeleteInput(title="틀린 이름"))
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(len(interview.history(self.project_id)["turns"]), 1)
        interview.delete_project(self.project_id, interview.DeleteInput(title="기존 프로젝트"))
        self.assertEqual(len(interview.history(other)["turns"]), 1)
        with interview.connection() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) AS count FROM interview_turn WHERE project_id=%s", (self.project_id,)).fetchone()["count"], 0)
        for operation in (lambda: interview.history(self.project_id),
                          lambda: interview.send_turn(self.project_id, self.data()),
                          lambda: interview.delete_project(self.project_id, interview.DeleteInput(title="기존 프로젝트"))):
            with self.assertRaises(HTTPException) as error:
                operation()
            self.assertEqual(error.exception.status_code, 404)
        interview.delete_project(other, interview.DeleteInput(title="보존할 프로젝트"))
        wiring.initialize(connect)
        self.assertEqual(interview.projects()["projects"], [])
        new_id = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="다시 시작"))["id"]
        self.assertGreater(new_id, other)

    def test_legacy_singleton_upgrade_preserves_chat_and_is_repeatable(self):
        with patch.object(model, "generate", return_value="기존 응답"):
            interview.send_turn(self.project_id, self.data("업그레이드 전 대화"))
        with connect() as db:
            db.execute("ALTER TABLE interview_project ADD CHECK (id = 1)")
            db.execute("ALTER TABLE interview_project ALTER COLUMN id DROP DEFAULT")
            db.execute("ALTER TABLE interview_project DROP COLUMN creation_id")
            db.execute("DROP SEQUENCE interview_project_id_seq")
        wiring.initialize(connect)
        wiring.initialize(connect)
        self.assertEqual(interview.history(self.project_id)["turns"][0]["answer"], "기존 응답")
        new_id = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="업그레이드 후 프로젝트"))["id"]
        self.assertGreater(new_id, self.project_id)

    def test_input_and_context_limit(self):
        for value in (" ", "x" * 4001):
            with self.assertRaises(ValidationError):
                self.data(value)
        with connect() as db:
            db.execute("""INSERT INTO interview_turn(request_id, project_id, content, answer, status, model)
                VALUES (%s, %s, %s, %s, 'completed', %s)""", (uuid4(), self.project_id, "x" * 30000, "y" * 30000, model.MODEL))
        with patch.object(model, "generate") as generate:
            with self.assertRaises(HTTPException) as error:
                interview.send_turn(self.project_id, self.data())
            self.assertEqual(error.exception.status_code, 409)
            generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
