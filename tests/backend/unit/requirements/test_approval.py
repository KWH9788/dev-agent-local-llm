"""Approval and editing boundaries against real PostgreSQL."""
import copy
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.platform.models import model
from dev_agent.engines.requirements.specification import service as requirements
from dev_agent.main import connect
from tests.unit.requirements.test_requirements import CONTENT


def ready_content():
    content = copy.deepcopy(CONTENT)
    content["open_questions"] = []
    content["requirements"][0]["scenarios"] += [
        {"kind": "exception", "steps": ["목록 조회 서버 오류를 발생시킨다"], "expected": "다시 시도 안내가 표시된다"},
        {"kind": "permission", "steps": ["팀원이 타인 업무를 API로 조회한다"], "expected": "접근이 거부된다"},
    ]
    return content


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        interview.initialize(connect)
        with connect() as db:
            db.execute("TRUNCATE requirement_approval, requirement_draft, interview_turn, interview_project RESTART IDENTITY CASCADE")
        self.project = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="승인 검증"))["id"]
        self.other = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="다른 프로젝트"))["id"]
        with patch.object(model, "generate", return_value="추가로 정리할 내용이 있나요?"):
            interview.send_turn(self.project, interview.TurnInput(request_id=uuid4(), content="팀원은 본인 업무를 조회하고 타인 업무는 거부합니다. 서버 오류에는 다시 시도를 안내합니다."))
        self.base = self.generate(ready_content())

    def generate(self, content):
        with patch.object(model, "generate", return_value=json.dumps(content)):
            return requirements.generate_draft(self.project, requirements.GenerateInput(request_id=uuid4()))

    def revision_input(self, base=None, **changes):
        base = base or self.base
        values = dict(request_id=uuid4(), base_version=base["version"],
                      expected_latest_version=requirements.list_drafts(self.project)["drafts"][0]["version"],
                      change_note="운영자가 업무 규칙과 시나리오를 검토해 보완함", content=copy.deepcopy(base["content"]))
        values.update(changes)
        return requirements.RevisionInput(**values)

    def approve(self, row=None, **changes):
        row = row or self.base
        return requirements.approve_draft(self.project, row["id"], requirements.ApprovalInput(**dict(dict(version=row["version"], confirmed=True), **changes)))

    def denied(self, status, operation):
        with self.assertRaises(HTTPException) as caught:
            operation()
        self.assertEqual(caught.exception.status_code, status)

    def test_http_check_revision_requires_reapproval_and_blocks_partial_contract(self):
        from tests.fixtures.verification_fixture import contract_content
        base = self.generate(contract_content())
        self.approve(base)
        content = copy.deepcopy(base["content"])
        content["requirements"][0]["scenarios"][1]["http_checks"][1]["request"]["body"]["title"] = {"$sample_text": 102}
        revised = requirements.revise_draft(self.project, base["id"], self.revision_input(base, content=content))
        self.denied(409, lambda: requirements.approved_document(self.project, revised["id"], revised["version"]))
        self.assertFalse(requirements.review_draft(self.project, revised["id"])["can_approve"])
        self.assertEqual(requirements.get_draft(self.project, base["id"]), base)
        content = copy.deepcopy(base["content"])
        content["requirements"][0]["scenarios"][0].pop("http_checks")
        partial = requirements.revise_draft(self.project, revised["id"], self.revision_input(revised, content=content))
        self.assertFalse(requirements.review_draft(self.project, partial["id"])["can_approve"])
        complete = requirements.revise_draft(self.project, partial["id"], self.revision_input(partial, content=base["content"]))
        self.approve(complete)
        self.assertEqual(requirements.approved_document(self.project, complete["id"], complete["version"])["document"]["content"], base["content"])

    def test_revision_preserves_base_ids_history_and_replay(self):
        content = copy.deepcopy(self.base["content"])
        content["requirements"][0]["title"] = "개인 업무 목록 조회"
        new_requirement = copy.deepcopy(content["requirements"][0])
        new_requirement["id"] = None
        content["requirements"].append(new_requirement)
        payload = self.revision_input(content=content)
        saved = requirements.revise_draft(self.project, self.base["id"], payload)
        self.assertEqual(saved["version"], 2)
        self.assertEqual(saved["parent_id"], self.base["id"])
        self.assertEqual(saved["origin"], "operator")
        self.assertEqual(saved["source_turns"], self.base["source_turns"])
        self.assertEqual(saved["content"]["requirements"][0]["id"], "REQ-001")
        new_id = saved["content"]["requirements"][1]["id"]
        self.assertTrue(new_id.startswith("REQ-"))
        self.assertNotEqual(new_id, "REQ-001")
        self.assertEqual(requirements.revise_draft(self.project, self.base["id"], payload), saved)
        self.assertEqual(requirements.get_draft(self.project, self.base["id"]), self.base)
        changed = payload.model_copy(update={"change_note": "다른 편집"})
        self.denied(409, lambda: requirements.revise_draft(self.project, self.base["id"], changed))
        self.denied(409, lambda: requirements.generate_draft(self.project, requirements.GenerateInput(request_id=saved["id"])))
        reduced = copy.deepcopy(saved["content"])
        reduced["requirements"].pop()
        third = requirements.revise_draft(self.project, saved["id"], self.revision_input(saved, content=reduced))
        reduced["requirements"].append(new_requirement)
        fourth = requirements.revise_draft(self.project, third["id"], self.revision_input(third, content=reduced))
        self.assertNotEqual(fourth["content"]["requirements"][1]["id"], new_id)

    def test_duplicate_or_unknown_requirement_ids_and_base_version_are_rejected(self):
        for identifier in ("unknown", "duplicate"):
            content = copy.deepcopy(self.base["content"])
            if identifier == "unknown":
                content["requirements"][0]["id"] = "REQ-999"
            else:
                content["requirements"].append(copy.deepcopy(content["requirements"][0]))
            self.denied(409, lambda: requirements.revise_draft(self.project, self.base["id"], self.revision_input(content=content)))
        self.denied(409, lambda: requirements.revise_draft(self.project, self.base["id"], self.revision_input(base_version=999)))
        self.assertEqual(len(requirements.list_drafts(self.project)["drafts"]), 1)

    def test_concurrent_edits_do_not_overwrite_each_other(self):
        payloads = [self.revision_input(), self.revision_input()]

        def save(payload):
            try:
                return requirements.revise_draft(self.project, self.base["id"], payload)["version"]
            except HTTPException as error:
                return error.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(save, payloads)), [2, 409])
        self.assertEqual(requirements.get_draft(self.project, self.base["id"]), self.base)

    def test_approval_binds_exact_version_and_revision_requires_new_approval(self):
        self.denied(409, lambda: requirements.approved_document(self.project, self.base["id"], 1))
        self.denied(422, lambda: self.approve(confirmed=False))
        self.denied(409, lambda: self.approve(version=2))
        approval = self.approve()
        self.assertEqual(approval["approved_by"], "initial-operator")
        self.assertEqual(approval["version"], 1)
        self.assertEqual(self.approve(), approval)
        self.assertEqual(requirements.approved_document(self.project, self.base["id"], 1)["document"], self.base)
        interview.initialize(connect)
        self.assertEqual(requirements.review_draft(self.project, self.base["id"])["approval"], approval)
        revised = requirements.revise_draft(self.project, self.base["id"], self.revision_input())
        self.assertIsNone(requirements.review_draft(self.project, revised["id"])["approval"])
        self.assertFalse(requirements.review_draft(self.project, self.base["id"])["available_for_implementation"])
        self.denied(409, lambda: requirements.approved_document(self.project, self.base["id"], 1))
        self.denied(409, lambda: self.approve(revised, version=1))
        self.denied(409, lambda: requirements.approved_document(self.project, revised["id"], 2))
        new_approval = self.approve(revised)
        self.assertEqual(requirements.approved_document(self.project, revised["id"], 2)["approval"], new_approval)
        self.assertEqual(requirements.review_draft(self.project, self.base["id"])["approval"], approval)

    def test_missing_fields_scenarios_and_unresolved_questions_block_approval(self):
        cases = []
        for field, value in (("open_questions", ["누가 승인하나요?"]), ("roles", []), ("in_scope", []), ("requirements", []), ("purpose", "미정")):
            content = ready_content()
            content[field] = value
            cases.append(content)
        for kind in ("normal", "exception", "permission"):
            content = ready_content()
            content["requirements"][0]["scenarios"] = [s for s in content["requirements"][0]["scenarios"] if s["kind"] != kind]
            cases.append(content)
        content = ready_content()
        content["roles"][0]["permissions"] = []
        cases.append(content)
        for content in cases:
            row = self.generate(content)
            review = requirements.review_draft(self.project, row["id"])
            self.assertTrue(review["blockers"])
            self.assertFalse(review["can_approve"])
            self.denied(409, lambda: self.approve(row))
        with connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM requirement_approval").fetchone()[0], 0)

    def test_new_conversation_and_failed_generation_make_prior_approval_unavailable(self):
        approval = self.approve()
        with patch.object(model, "generate", side_effect=model.ModelError("unavailable")):
            interview.send_turn(self.project, interview.TurnInput(request_id=uuid4(), content="업무 규칙을 바꿉니다"))
        review = requirements.review_draft(self.project, self.base["id"])
        self.assertTrue(any("대화" in blocker for blocker in review["blockers"]))
        self.assertEqual(review["approval"], approval)
        self.denied(409, lambda: requirements.approved_document(self.project, self.base["id"], 1))
        with patch.object(model, "generate", return_value="내용을 정리했습니다"):
            interview.send_turn(self.project, interview.TurnInput(request_id=uuid4(), content="새 규칙입니다"))
        regenerated = self.generate(ready_content())
        self.approve(regenerated)
        with patch.object(model, "generate", side_effect=model.ModelError("unavailable")):
            failed = requirements.generate_draft(self.project, requirements.GenerateInput(request_id=uuid4()))
        self.denied(409, lambda: requirements.approved_document(self.project, regenerated["id"], regenerated["version"]))
        self.denied(409, lambda: self.approve(failed))
        # A failed attempt does not trap the project: an explicit revision of a completed version can recover.
        revised = requirements.revise_draft(self.project, regenerated["id"], self.revision_input(regenerated))
        self.approve(revised)
        self.assertTrue(requirements.review_draft(self.project, revised["id"])["available_for_implementation"])

    def test_project_isolation_lock_and_delete(self):
        for operation in (lambda: requirements.review_draft(self.other, self.base["id"]),
                          lambda: requirements.approve_draft(self.other, self.base["id"], requirements.ApprovalInput(version=1, confirmed=True)),
                          lambda: requirements.revise_draft(self.other, self.base["id"], self.revision_input()),
                          lambda: requirements.approved_document(self.other, self.base["id"], 1)):
            self.denied(404, operation)
        with interview.connection() as db:
            interview.acquire(db)
            try:
                self.denied(409, lambda: self.approve())
                self.denied(409, lambda: requirements.revise_draft(self.project, self.base["id"], self.revision_input()))
                self.denied(409, lambda: requirements.approved_document(self.project, self.base["id"], 1))
            finally:
                db.execute("SELECT pg_advisory_unlock(%s)", (interview.LOCK,))
        self.approve()
        interview.delete_project(self.project, interview.DeleteInput(title="승인 검증"))
        with connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM requirement_approval").fetchone()[0], 0)
        self.assertEqual(interview.history(self.other)["turns"], [])

    def test_upgrade_preserves_existing_generated_document(self):
        with connect() as db:
            db.execute("DROP TABLE requirement_approval")
            for column in ("parent_id", "origin", "change_note", "revision_request"):
                db.execute(f"ALTER TABLE requirement_draft DROP COLUMN {column}")
        interview.initialize(connect)
        interview.initialize(connect)
        self.assertEqual(requirements.get_draft(self.project, self.base["id"]), self.base)
        self.assertTrue(requirements.review_draft(self.project, self.base["id"])["can_approve"])
        self.approve()

    def test_unsupported_document_schema_is_not_approved_or_handed_off(self):
        with connect() as db:
            db.execute("UPDATE requirement_draft SET schema_version=999 WHERE id=%s", (self.base["id"],))
        self.assertTrue(any("형식 버전" in blocker for blocker in requirements.review_draft(self.project, self.base["id"])["blockers"]))
        self.denied(409, lambda: self.approve())
        self.denied(409, lambda: requirements.revise_draft(self.project, self.base["id"], self.revision_input()))
        self.denied(409, lambda: requirements.approved_document(self.project, self.base["id"], 1))

    def test_malformed_revision_and_false_confirmation_are_not_coerced(self):
        invalid = copy.deepcopy(self.base["content"])
        invalid["approved"] = True
        with self.assertRaises(ValidationError):
            self.revision_input(content=invalid)
        for confirmed in ("true", 1, None):
            with self.assertRaises(ValidationError):
                requirements.ApprovalInput(version=1, confirmed=confirmed)


if __name__ == "__main__":
    unittest.main()
