"""Approval, worker claims, timeout and evidence boundaries against PostgreSQL."""

import json
import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, HTTPException
from pydantic import ValidationError

from dev_agent.engines.development.generation import code_model
from dev_agent.engines.development.execution import service as execution
from dev_agent.engines.development.generation import service as generation
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.platform.models import model
from dev_agent.engines.requirements.specification import service as requirements
from dev_agent.main import connect, wiring
from tests.unit.requirements.test_approval import ready_content


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        wiring.initialize(connect)
        with connect() as db:
            db.execute("""TRUNCATE execution_run, generated_check, code_generation, requirement_approval,
                requirement_draft, interview_turn, interview_project RESTART IDENTITY CASCADE""")
        self.project = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="실행 검사"))["id"]
        self.other = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="다른 프로젝트"))["id"]
        with patch.object(model, "generate", return_value="확인"):
            interview.send_turn(self.project, interview.TurnInput(request_id=uuid4(), content="본인 업무만 조회"))
        with patch.object(model, "generate", return_value=json.dumps(ready_content())):
            self.document = requirements.generate_draft(self.project, requirements.GenerateInput(request_id=uuid4()))
        requirements.approve_draft(self.project, self.document["id"], requirements.ApprovalInput(version=1, confirmed=True))
        self.generation_id = uuid4()
        generation.start(self.project, generation.GenerateInput(request_id=self.generation_id,
            document_id=self.document["id"], version=1), BackgroundTasks())
        self.files = {"app.py": "VALUE=1", "test_app.py": "import unittest", "README.md": "read"}
        self.plan = {"runtime": "python-3.12-stdlib", "reason": "기존 요구사항을 표준 라이브러리로 구현 가능"}
        with patch.object(code_model, "generate_artifact", return_value=(self.files, self.plan)):
            generation.generate_in_background(self.generation_id)
        self.payload = execution.RunInput(request_id=uuid4())

    def reserve(self):
        return execution.reserve(self.project, self.generation_id, self.payload)

    def denied(self, operation):
        with self.assertRaises(HTTPException) as caught:
            operation()
        self.assertEqual(caught.exception.status_code, 409)

    def test_reservation_claim_and_evidence_reference_exact_generation(self):
        with self.assertRaises(ValidationError):
            execution.RunInput(request_id=uuid4(), exit_code=0)
        row = self.reserve()
        self.assertNotIn("token", row)
        self.assertEqual(self.reserve(), row)
        claimed = execution.claim(self.payload.request_id)
        self.assertEqual(claimed["document_version"], 1)
        self.assertEqual(claimed["implementation"], self.plan)
        self.assertEqual(claimed["files"], self.files)
        with self.assertRaises(ValueError):
            execution.claim(self.payload.request_id)
        token = UUID(claimed["execution"]["token"])
        with self.assertRaises(ValueError):
            execution.update(self.payload.request_id, uuid4(), "build", "")
        with self.assertRaises(ValueError):
            execution.update(self.payload.request_id, token, "build", "", 0)
        for stage in ("build", "startup", "tests"):
            execution.update(self.payload.request_id, token, stage, stage)
        saved = execution.update(self.payload.request_id, token, "tests", "all\x00passed", 0)
        self.assertEqual((saved["status"], saved["exit_code"]), ("completed", 0))
        self.assertEqual(saved["log"], "all\\0passed")
        self.assertEqual(execution.update(self.payload.request_id, token, "tests", "all\x00passed", 0), saved)
        wiring.initialize(connect)
        self.assertEqual(execution.get_run(self.project, self.generation_id, row["id"]), saved)

    def test_global_slot_is_held_from_reservation_until_failure_or_cancellation(self):
        self.reserve()
        self.denied(lambda: interview.send_turn(self.other, interview.TurnInput(request_id=uuid4(), content="질문")))
        self.denied(lambda: generation.start(self.project, generation.GenerateInput(
            request_id=uuid4(), document_id=self.document["id"], version=1), BackgroundTasks()))
        self.denied(lambda: execution.reserve(self.project, self.generation_id, execution.RunInput(request_id=uuid4())))
        execution.cancel(self.project, self.generation_id, self.payload.request_id)
        self.payload = execution.RunInput(request_id=uuid4())
        self.reserve()
        claimed = execution.claim(self.payload.request_id)
        self.denied(lambda: execution.cancel(self.project, self.generation_id, self.payload.request_id))
        saved = execution.update(self.payload.request_id, UUID(claimed["execution"]["token"]), "build", "import stalled", 124)
        self.assertEqual(saved["status"], "failed")
        with patch.object(model, "generate", return_value="응답"):
            self.assertEqual(interview.send_turn(self.other, interview.TurnInput(request_id=uuid4(), content="질문"))["status"], "completed")

    def test_stale_approval_is_checked_at_reservation_and_worker_claim(self):
        self.reserve()
        with connect() as db:
            db.execute("DELETE FROM requirement_approval WHERE document_id=%s", (self.document["id"],))
        with self.assertRaises(ValueError):
            execution.claim(self.payload.request_id)
        row = execution.get_run(self.project, self.generation_id, self.payload.request_id)
        self.assertEqual((row["status"], row["error"]), ("failed", "stale_generation"))
        self.payload = execution.RunInput(request_id=uuid4())
        self.denied(self.reserve)

    def test_expired_worker_and_older_stage_cannot_publish_a_success(self):
        self.reserve()
        claimed = execution.claim(self.payload.request_id)
        token = UUID(claimed["execution"]["token"])
        execution.update(self.payload.request_id, token, "startup", "running")
        with self.assertRaises(ValueError):
            execution.update(self.payload.request_id, token, "build", "old update")
        with connect() as db:
            db.execute("UPDATE execution_run SET lease_until=now()-interval '1 second' WHERE id=%s",
                       (self.payload.request_id,))
        row = execution.get_run(self.project, self.generation_id, self.payload.request_id)
        self.assertEqual((row["status"], row["error"]), ("failed", "worker_timeout"))
        with self.assertRaises(ValueError):
            execution.update(self.payload.request_id, token, "tests", "late result", 0)
        with self.assertRaises(ValueError):
            execution.update(self.payload.request_id, token, "startup", "running")

    def test_project_boundary_and_cascade_cleanup(self):
        self.reserve()
        with self.assertRaises(HTTPException) as caught:
            execution.get_run(self.other, self.generation_id, self.payload.request_id)
        self.assertEqual(caught.exception.status_code, 404)
        execution.cancel(self.project, self.generation_id, self.payload.request_id)
        interview.delete_project(self.project, interview.DeleteInput(title="실행 검사"))
        with connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM execution_run").fetchone()[0], 0)
