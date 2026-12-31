"""Approval-bound code generation and local model policy."""
import json
import threading
import unittest
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from fastapi import BackgroundTasks, HTTPException

from dev_agent.platform.shared import artifacts
from dev_agent.engines.development.generation import code_model
from dev_agent.engines.development.generation import service as generation
from dev_agent.engines.development.generation import official_docs
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.platform.models import model
from dev_agent.engines.requirements.specification import service as requirements
from dev_agent.main import connect, wiring
from tests.unit.requirements.test_approval import ready_content


class CodeGenerationTests(unittest.TestCase):
    def setUp(self):
        wiring.initialize(connect)
        with connect() as db:
            db.execute("""TRUNCATE execution_run, generated_check, code_generation, requirement_approval,
                requirement_draft, interview_turn, interview_project RESTART IDENTITY CASCADE""")
        self.project = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="생성 검사"))["id"]
        self.other = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="다른 프로젝트"))["id"]
        with patch.object(model, "generate", return_value="확인했습니다"):
            interview.send_turn(self.project, interview.TurnInput(request_id=uuid4(), content="팀원은 본인 업무만 조회합니다."))
        with patch.object(model, "generate", return_value=json.dumps(ready_content())):
            self.document = requirements.generate_draft(self.project, requirements.GenerateInput(request_id=uuid4()))
        self.request_id = uuid4()
        self.data = generation.GenerateInput(request_id=self.request_id, document_id=self.document["id"], version=self.document["version"])

    def approve(self):
        requirements.approve_draft(self.project, self.document["id"], requirements.ApprovalInput(version=1, confirmed=True))

    def test_unapproved_and_wrong_version_do_not_start(self):
        with patch.object(code_model, "generate_artifact") as client:
            with self.assertRaises(HTTPException) as caught:
                generation.start(self.project, self.data, BackgroundTasks())
            self.assertEqual(caught.exception.status_code, 409)
            self.approve()
            wrong = self.data.model_copy(update={"version": 2})
            with self.assertRaises(HTTPException):
                generation.start(self.project, wrong, BackgroundTasks())
            client.assert_not_called()
        self.assertEqual(generation.list_generations(self.project)["generations"], [])

    def test_approved_document_is_reserved_once_and_output_is_recorded(self):
        self.approve()
        background = BackgroundTasks()
        row = generation.start(self.project, self.data, background)
        self.assertEqual(row["status"], "pending")
        self.assertEqual(len(background.tasks), 1)
        self.assertEqual(generation.start(self.project, self.data, BackgroundTasks())["id"], row["id"])
        with self.assertRaises(HTTPException):
            generation.start(self.project, self.data.model_copy(update={"request_id": uuid4()}), BackgroundTasks())
        with self.assertRaises(HTTPException):
            generation.get_generation(self.other, self.request_id)
        files = {"app.py": "print('app')", "test_app.py": "print('test')", "README.md": "실행 안내"}
        with patch.object(code_model, "generate_artifact", return_value=(files, None)) as client:
            generation.generate_in_background(self.request_id)
        stored = generation.get_generation(self.project, self.request_id)
        self.assertEqual(stored["status"], "completed")
        self.assertEqual(stored["files"], files)
        self.assertEqual(set(stored["files_sha256"]), set(files))
        self.assertEqual(stored["document"]["content"]["requirements"][0]["id"], "REQ-001")
        self.assertEqual(stored["document_version"], self.document["version"])
        client.assert_called_once_with(stored["document"])

    def test_official_handoff_reaches_model_http_with_approval_and_empty_result(self):
        content = ready_content()
        content["requirements"][0]["title"] = "세계은행 SP.POP.TOTL 조회"
        content["requirements"].append({**content["requirements"][0], "title": "메모", "description": "메모를 표시한다"})
        with patch.object(model, "generate", return_value=json.dumps(content)):
            draft = requirements.generate_draft(self.project, requirements.GenerateInput(request_id=uuid4()))
        requirements.approve_draft(self.project, draft["id"],
                                   requirements.ApprovalInput(version=draft["version"], confirmed=True))
        data = generation.GenerateInput(request_id=self.request_id, document_id=draft["id"], version=draft["version"])
        row = generation.start(self.project, data, BackgroundTasks())
        snapshot = {
            "api_version": "v2", "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "documents": [{"indicator": "SP.POP.TOTL", "title": "인구",
                           "sources": {"metadata": official_docs.BASE + "/indicator/SP.POP.TOTL"}}],
        }
        received = []
        files = {"app.py": "pass", "test_app.py": "pass", "README.md": "검사"}

        class Receiver(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                body = {"model": code_model.MODEL, "choices": [{"finish_reason": "stop",
                        "message": {"content": json.dumps({"files": files})}}]}
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

        with TemporaryDirectory() as directory, ThreadingHTTPServer(("127.0.0.1", 0), Receiver) as receiver:
            cache = Path(directory) / "world-bank.json"
            cache.write_text(json.dumps(snapshot), encoding="utf-8")
            server = threading.Thread(target=receiver.serve_forever, daemon=True)
            server.start()
            try:
                with patch.dict("os.environ", {"WORLD_BANK_DOCS_CACHE": str(cache),
                                                "CODE_MODEL_URL": f"http://127.0.0.1:{receiver.server_port}/v1",
                                                "CODE_MODEL_ALLOWED_IP": "127.0.0.1"}):
                    generation.generate_in_background(self.request_id)
            finally:
                receiver.shutdown()
                server.join(3)

        stored = generation.get_generation(self.project, self.request_id)
        self.assertEqual(stored["status"], "completed", stored.get("error"))
        request, = received
        self.assertIn("public_data_transport", request["messages"][0]["content"])
        payload = json.loads(request["messages"][1]["content"])
        self.assertEqual(payload.pop("document"), row["document"])
        self.assertEqual(stored["document"], row["document"])
        self.assertEqual(payload, stored["official_api_context"])
        report = official_docs.verify_handoff(snapshot, row["document"], payload["official_documents"])
        self.assertEqual(report["verified_requirements"], 2)
        match, empty = payload["official_documents"]["references"]
        self.assertEqual(match["documents"], snapshot["documents"])
        self.assertEqual(empty["documents"], [])
        self.assertEqual(payload["public_data_transport"]["requirement_ids"], [match["requirement_id"]])
        self.assertEqual(payload["public_data_transport"]["path"], "/_dev_agent/public-data/world-bank/observations")

    def test_missing_configured_official_snapshot_stops_before_model_call(self):
        self.approve()
        generation.start(self.project, self.data, BackgroundTasks())
        with TemporaryDirectory() as directory:
            with (patch.dict("os.environ", {"WORLD_BANK_DOCS_CACHE": str(Path(directory) / "missing.json")}),
                  patch.object(code_model, "generate_artifact") as client):
                generation.generate_in_background(self.request_id)
                client.assert_not_called()
        row = generation.get_generation(self.project, self.request_id)
        self.assertEqual((row["status"], row["error"]), ("failed", "official_documents_unavailable"))

    def test_ui_assets_are_stored_and_hashed_with_the_generation(self):
        import hashlib
        from tests.unit.development.test_ui_assets import AssetTests
        self.approve()
        generation.start(self.project,self.data,BackgroundTasks())
        files=AssetTests().files()
        with patch.object(code_model,'generate_artifact',return_value=(files,None)):
            generation.generate_in_background(self.request_id)
        stored=generation.get_generation(self.project,self.request_id)
        self.assertEqual(stored['files'],files)
        self.assertEqual(stored['files_sha256'],{name:hashlib.sha256(value.encode()).hexdigest() for name,value in files.items()})

    def test_new_conversation_invalidates_earlier_approval(self):
        self.approve()
        with patch.object(model, "generate", return_value="확인했습니다"):
            interview.send_turn(self.project, interview.TurnInput(request_id=uuid4(), content="추가 내용입니다."))
        with self.assertRaises(HTTPException) as caught:
            generation.start(self.project, self.data, BackgroundTasks())
        self.assertEqual(caught.exception.status_code, 409)

    def test_mismatched_approval_record_is_not_reused(self):
        self.approve()
        with connect() as db:
            db.execute("UPDATE requirement_approval SET version=2 WHERE document_id=%s", (self.document["id"],))
        with self.assertRaises(HTTPException):
            requirements.approved_document(self.project, self.document["id"], 1)
        with self.assertRaises(HTTPException):
            self.approve()
        with patch.object(code_model, "generate_artifact") as client:
            with self.assertRaises(HTTPException) as caught:
                generation.start(self.project, self.data, BackgroundTasks())
            self.assertEqual(caught.exception.status_code, 409)
            client.assert_not_called()

    def test_model_failure_is_not_recorded_as_success(self):
        self.approve()
        generation.start(self.project, self.data, BackgroundTasks())
        with patch.object(code_model, "generate_artifact", side_effect=model.ModelError("unavailable")):
            generation.generate_in_background(self.request_id)
        row = generation.get_generation(self.project, self.request_id)
        self.assertEqual((row["status"], row["error"], row["files"]), ("failed", "unavailable", None))

    def test_preparation_failure_preserves_approval_without_inference_or_output(self):
        from dev_agent.platform.models import model_runtime
        self.approve()
        generation.start(self.project, self.data, BackgroundTasks())
        with patch.dict("os.environ", {"CODE_MODEL_URL": "http://127.0.0.1:8001/v1", "CODE_MODEL_ALLOWED_IP": "127.0.0.1"}), \
                patch.object(model_runtime, "prepare", side_effect=model.ModelError("model_preparation_failed")), \
                patch("urllib.request.OpenerDirector.open") as inference:
            generation.generate_in_background(self.request_id)
            inference.assert_not_called()
        row = generation.get_generation(self.project, self.request_id)
        self.assertEqual((row["status"], row["error"], row["files"]), ("failed", "model_preparation_failed", None))
        self.assertEqual(requirements.approved_document(self.project, self.document["id"], 1)["document"]["id"], self.document["id"])

    def test_approval_is_rechecked_when_background_work_starts(self):
        self.approve()
        generation.start(self.project, self.data, BackgroundTasks())
        with connect() as db:
            db.execute("DELETE FROM requirement_approval WHERE document_id=%s", (self.document["id"],))
        with patch.object(code_model, "generate_artifact") as client:
            generation.generate_in_background(self.request_id)
            client.assert_not_called()
        row = generation.get_generation(self.project, self.request_id)
        self.assertEqual((row["status"], row["error"]), ("failed", "stale_approval"))

    def test_reserved_slot_blocks_other_projects_before_worker_starts(self):
        self.approve()
        generation.start(self.project, self.data, BackgroundTasks())
        turn = interview.TurnInput(request_id=uuid4(), content="다른 프로젝트 인터뷰")
        with patch.object(model, "generate", return_value="확인") as client:
            with self.assertRaises(HTTPException) as caught:
                interview.send_turn(self.other, turn)
            self.assertEqual(caught.exception.status_code, 409)
            client.assert_not_called()
            with patch.object(code_model, "generate_artifact", side_effect=model.ModelError("unavailable")):
                generation.generate_in_background(self.request_id)
            self.assertEqual(interview.send_turn(self.other, turn)["status"], "completed")

    def test_document_cannot_change_while_model_uses_it(self):
        self.approve()
        generation.start(self.project, self.data, BackgroundTasks())
        entered = threading.Event()
        release = threading.Event()
        files = {"app.py": "app", "test_app.py": "test", "README.md": "guide"}
        def slow_generate(document):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test timed out")
            return files, None
        with patch.object(code_model, "generate_artifact", side_effect=slow_generate), patch.object(model, "generate", return_value="확인"):
            worker = threading.Thread(target=generation.generate_in_background, args=(self.request_id,))
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                with self.assertRaises(HTTPException) as caught:
                    interview.send_turn(self.project, interview.TurnInput(request_id=uuid4(), content="추가 대화"))
                self.assertEqual(caught.exception.status_code, 409)
            finally:
                release.set()
                worker.join(5)
            self.assertFalse(worker.is_alive())
        self.assertEqual(generation.get_generation(self.project, self.request_id)["status"], "completed")

    def test_restart_marks_unfinished_work_as_failed(self):
        self.approve()
        generation.start(self.project, self.data, BackgroundTasks())
        wiring.initialize(connect)
        row = generation.get_generation(self.project, self.request_id)
        self.assertEqual((row["status"], row["error"]), ("failed", "interrupted"))
        with patch.object(code_model, "generate_artifact") as client:
            generation.generate_in_background(self.request_id)
            client.assert_not_called()


class CodeModelPolicyTests(unittest.TestCase):
    def test_json_object_contract_rejects_fenced_or_truncated_answers(self):
        class Response:
            answer = '{"ok":true}'
            finish = 'stop'
            raw = None
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, size):
                if self.raw is not None:
                    return self.raw
                return json.dumps({'model': code_model.MODEL, 'choices': [
                    {'finish_reason': self.finish, 'message': {'content': self.answer}}]}).encode()
        response = Response()
        sent = []
        class Opener:
            def open(self, request, **kwargs):
                sent.append(json.loads(request.data))
                return response
        with patch.dict('os.environ', {'CODE_MODEL_URL': 'http://127.0.0.1:8000/v1', 'CODE_MODEL_ALLOWED_IP': '127.0.0.1'}), patch.object(code_model.urllib.request, 'build_opener', return_value=Opener()):
            self.assertEqual(code_model.request_json('독립 검사', {'document': '합성'}), {'ok': True})
            self.assertEqual(sent[0]['response_format'], {'type': 'json_object'})
            self.assertEqual(len(sent[0]['messages']), 2)
            code_model.request_json('독립 검사', {}, schema={'type': 'object'})
            self.assertEqual(sent[-1]['response_format']['type'], 'json_schema')
            self.assertTrue(sent[-1]['response_format']['json_schema']['strict'])
            response.answer = '```json\n{"ok":true}\n```'
            with self.assertRaisesRegex(model.ModelError, 'invalid_json_response'):
                code_model.request_json('독립 검사', {})
            response.answer, response.finish = '{"ok":true}', 'length'
            with self.assertRaisesRegex(model.ModelError, '^response_truncated$'):
                code_model.request_json('독립 검사', {})
            response.raw = b'{"choices":[]}'
            with self.assertRaisesRegex(model.ModelError, '^invalid_model_response$'):
                code_model.request_json('독립 검사', {})
            with patch.object(Opener, 'open', side_effect=TimeoutError('private endpoint')):
                with self.assertRaisesRegex(model.ModelError, '^timeout$'):
                    code_model.request_json('독립 검사', {})

    def test_runtime_selection_and_legacy_files_are_validated(self):
        python_files = {"app.py": "pass", "test_app.py": "pass", "README.md": "read"}
        self.assertEqual(artifacts.validate(python_files, None), "python-3.12-stdlib")
        node_files = {"app.mjs": "export {}", "test_app.mjs": "export {}", "README.md": "read"}
        plan = {"runtime": "node-22-stdlib", "reason": "요구사항의 JavaScript 표준 API 사용"}
        self.assertEqual(artifacts.validate(node_files, plan), "node-22-stdlib")
        for files, invalid in (
            (python_files, plan), (node_files, None),
            (node_files, {**plan, "runtime": "untrusted-image"}),
            (node_files, {**plan, "reason": ""}),
            (node_files, {**plan, "command": "curl external-service"}),
        ):
            with self.assertRaises(ValueError):
                artifacts.validate(files, invalid)

    def test_only_configured_private_address_is_allowed(self):
        with patch.dict("os.environ", {"CODE_MODEL_URL": "http://8.8.8.8:8000/v1", "CODE_MODEL_ALLOWED_IP": "8.8.8.8"}):
            with self.assertRaises(model.ModelError):
                code_model.generate({})
        with patch.dict("os.environ", {"CODE_MODEL_URL": "http://127.0.0.1:8000/v1", "CODE_MODEL_ALLOWED_IP": "127.0.0.2"}):
            with self.assertRaises(model.ModelError):
                code_model.generate({})

    def test_model_mismatch_and_extra_files_are_rejected(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, size): return json.dumps(self.data).encode()
        class Opener:
            def open(self, *args, **kwargs): return response
        response = Response()
        valid = {"app.py": "a", "test_app.py": "b", "README.md": "c"}
        with patch.dict("os.environ", {"CODE_MODEL_URL": "http://127.0.0.1:8000/v1", "CODE_MODEL_ALLOWED_IP": "127.0.0.1"}), patch.object(code_model.urllib.request, "build_opener", return_value=Opener()):
            for name, files, error in (
                ("other-model", valid, "invalid_model_response"),
                (code_model.MODEL, dict(valid, **{"../outside": "bad"}), "invalid_generated_files"),
            ):
                response.data = {"model": name, "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"files": files})}}]}
                with self.assertRaisesRegex(model.ModelError, f'^{error}$'):
                    code_model.generate({})
            response.data = {"model": code_model.MODEL, "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"files": valid})}}]}
            self.assertEqual(code_model.generate({}), valid)
            node_files = {"app.mjs": "export {}", "test_app.mjs": "export {}", "README.md": "read"}
            plan = {"runtime": "node-22-stdlib", "reason": "JavaScript 표준 라이브러리로 구현 가능한 요구사항"}
            response.data["choices"][0]["message"]["content"] = json.dumps({"files": node_files, "implementation": plan})
            self.assertEqual(code_model.generate_artifact({}), (node_files, plan))
