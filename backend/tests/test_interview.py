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

from dev_agent import interview, model
from dev_agent.main import connect


class ModelHandler(BaseHTTPRequestHandler):
    mode = "ok"
    requests = []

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
        result = {"model": model.MODEL if self.mode != "wrong-model" else "other",
                  "choices": [{"message": {"content": "누가 사용할 앱인가요?"},
                               "finish_reason": "stop" if self.mode != "truncated" else "length"}]}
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

    def test_failure_redirect_wrong_model_and_truncation_are_not_success(self):
        for mode in ("failure", "redirect", "wrong-model", "truncated"):
            with self.subTest(mode=mode):
                ModelHandler.mode = mode
                with self.assertRaisesRegex(model.ModelError, "^unavailable$"):
                    model.generate([])
        self.assertEqual(len(ModelHandler.requests), 4)  # No retry or fallback.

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
        with patch("urllib.request.OpenerDirector.open", side_effect=TimeoutError("private secret")) as network:
            with self.assertRaisesRegex(model.ModelError, "^unavailable$"):
                model.generate([])
            network.assert_called_once()


class InterviewTests(unittest.TestCase):
    def setUp(self):
        interview.initialize(connect)
        with connect() as db:
            db.execute("TRUNCATE interview_turn RESTART IDENTITY")

    def data(self, content="팀 업무 앱", request_id=None):
        return interview.TurnInput(request_id=request_id or uuid4(), content=content)

    def test_persist_reopen_idempotency_and_context(self):
        first = self.data()
        with patch.object(model, "generate", return_value="누가 사용하나요?") as generate:
            saved = interview.send_turn(first)
            self.assertEqual(saved["status"], "completed")
            self.assertEqual(interview.send_turn(first)["sequence"], saved["sequence"])
            generate.assert_called_once()
        with patch.object(model, "generate", return_value="어떤 업무인가요?") as generate:
            interview.send_turn(self.data("우리 팀입니다"))
            self.assertEqual([m["role"] for m in generate.call_args.args[0]], ["user", "assistant", "user"])
        reopened = interview.history()
        self.assertEqual(len(reopened["turns"]), 2)
        self.assertEqual(reopened["turns"][0]["content"], first.content)
        with self.assertRaises(HTTPException) as error:
            interview.send_turn(self.data("다른 질문", first.request_id))
        self.assertEqual(error.exception.status_code, 409)

    def test_failures_preserved_and_excluded_from_next_context(self):
        with patch.object(model, "generate", side_effect=model.ModelError("unavailable")):
            saved = interview.send_turn(self.data())
        self.assertEqual(saved["status"], "failed")
        self.assertIsNone(saved["answer"])
        self.assertEqual(interview.history()["turns"][0]["content"], "팀 업무 앱")
        with patch.object(model, "generate", return_value="질문") as generate:
            interview.send_turn(self.data("다시 질문"))
            self.assertEqual(len(generate.call_args.args[0]), 1)

    def test_pending_visible_and_concurrent_request_blocked(self):
        started, finish = threading.Event(), threading.Event()
        results = []

        def delayed(messages):
            started.set()
            if not finish.wait(10):
                raise AssertionError("test timed out")
            return "응답"

        with patch.object(model, "generate", side_effect=delayed):
            worker = threading.Thread(target=lambda: results.append(interview.send_turn(self.data())))
            worker.start()
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(interview.history()["turns"][0]["status"], "pending")
                with self.assertRaises(HTTPException) as error:
                    interview.send_turn(self.data())
                self.assertEqual(error.exception.status_code, 409)
            finally:
                finish.set()
                worker.join(10)
        self.assertEqual(results[0]["status"], "completed")

    def test_abandoned_request_recovered_without_regeneration(self):
        data = self.data()
        with connect() as db:
            db.execute("""INSERT INTO interview_turn(request_id, project_id, content, status, model)
                VALUES (%s, 1, %s, 'pending', %s)""", (data.request_id, data.content, model.MODEL))
        turn = interview.history()["turns"][0]
        self.assertEqual((turn["status"], turn["error"]), ("failed", "interrupted"))
        with patch.object(model, "generate") as generate:
            self.assertEqual(interview.send_turn(data)["status"], "failed")
            generate.assert_not_called()

    def test_input_and_context_limit(self):
        for value in (" ", "x" * 4001):
            with self.assertRaises(ValidationError):
                self.data(value)
        with connect() as db:
            db.execute("""INSERT INTO interview_turn(request_id, project_id, content, answer, status, model)
                VALUES (%s, 1, %s, %s, 'completed', %s)""", (uuid4(), "x" * 30000, "y" * 30000, model.MODEL))
        with patch.object(model, "generate") as generate:
            with self.assertRaises(HTTPException) as error:
                interview.send_turn(self.data())
            self.assertEqual(error.exception.status_code, 409)
            generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
