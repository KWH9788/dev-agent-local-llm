import copy
import json
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.platform.models import model
from dev_agent.engines.requirements.specification import service as requirements
from dev_agent.main import connect, wiring


CONTENT = {
    "purpose": "팀 업무 관리", "roles": [{"name": "팀원", "permissions": ["본인 업무 조회"]}],
    "in_scope": ["업무 조회"], "out_of_scope": ["결제"],
    "requirements": [{"title": "업무 조회", "description": "팀원은 본인 업무를 조회한다.",
                      "scenarios": [{"kind": "normal", "steps": ["본인 업무 목록을 연다"], "expected": "본인 업무가 표시된다"}]}],
    "open_questions": ["타인 업무 요청의 처리 방식은 무엇인가요?"],
}


class DraftBoundaryTests(unittest.TestCase):
    def test_single_user_grant_requires_customer_scope_and_existing_role_action(self):
        candidate = copy.deepcopy(CONTENT)
        candidate["roles"] = [{"name": "단일 사용자", "permissions": ["재고 목록에서 품목 추가, 수정"]}]
        candidate["open_questions"] = []
        cases = candidate["requirements"][0]["scenarios"]
        cases[0].update(steps=["재고 목록에 품목 추가"], expected="변경된 재고 목록이 보인다.")
        cases.append(dict(kind="exception", steps=["빈 품목명 입력"], expected="저장을 거부한다."))
        statement = "로그인 없는 단일 사용자용 앱입니다. 재고 목록에 품목 추가 및 수정이 필요합니다."
        def draft(text, doc=candidate):
            return requirements.model_draft(json.dumps(doc), turns=[{"content": text}])
        complete = draft(statement)
        self.assertFalse(complete["open_questions"])
        grant = complete["requirements"][0]["scenarios"][-1]
        self.assertEqual(grant["kind"], "permission")
        self.assertEqual(grant["expected"], cases[0]["expected"])
        for text in ("로그인 없는 단일 사용자용 앱입니다.", "재고 목록에 품목 추가",
                     statement + " 단, 품목 추가는 관리자만 가능합니다.",
                     "단일 사용자용 앱입니다. 로그인 없이 재고 목록에 품목 추가 금지."):
            self.assertTrue(draft(text)["open_questions"])
        self.assertTrue(draft(statement, dict(candidate, roles=[{"name":"단일 사용자", "permissions":["재고 조회"]}]))["open_questions"])
        explicit = ["어떤 권한을 허용하나요?"]
        self.assertEqual(draft(statement, dict(candidate, open_questions=explicit))["open_questions"], explicit)
        self.assertEqual(len(cases), 2)

    def test_generated_schema_scopes_scenarios_to_requirements(self):
        schema = requirements.draft_schema()
        self.assertFalse(schema["additionalProperties"])
        self.assertNotIn("scenarios", schema["properties"])
        self.assertIn("scenarios", schema["$defs"]["Requirement"]["required"])
        self.assertNotIn("http_checks", schema["$defs"]["Scenario"]["properties"])
        self.assertIn("http_checks", requirements.Scenario.model_fields)

    def test_customer_statements_are_separate_from_unconfirmed_suggestions(self):
        turns = [
            {"sequence": 5, "content": "재고를 예약합니다.", "answer": "관리자만 예약할까요?"},
            {"sequence": 9, "content": "아니요. 직원도 가능합니다.", "answer": "보관 기한은 하루로 할까요?"},
        ]
        before = copy.deepcopy(turns)
        data = requirements.analysis_request("비품", turns)
        self.assertEqual([turn["content"] for turn in data["turns"]], [turn["content"] for turn in turns])
        self.assertEqual(data["turns"][1]["previous_assistant"], turns[0]["answer"])
        self.assertNotIn(turns[-1]["answer"], json.dumps(data, ensure_ascii=False))
        self.assertEqual(turns, before)

    def test_missing_kinds_prompt_for_business_rules_without_fabricating_scenarios(self):
        content = copy.deepcopy(CONTENT)
        content["open_questions"] = []
        content["requirements"].append({"title": "출고", "description": "출고 처리",
                                         "scenarios": [{"kind": "permission", "steps": ["직원이 출고한다"],
                                                        "expected": "처리 가능"}]})
        draft = requirements.model_draft(json.dumps(content))
        self.assertEqual(len(draft["open_questions"]), 2)
        self.assertTrue(all(item["title"] in question for item, question in
                            zip(content["requirements"], draft["open_questions"], strict=True)))
        for old, new in zip(content["requirements"], draft["requirements"], strict=True):
            self.assertEqual(old["scenarios"], new["scenarios"])

    def test_keep_explicit_unknowns_and_collapse_only_duplicate_questions(self):
        content = copy.deepcopy(CONTENT)
        content["open_questions"] = ["  보관 기한은? ", "보관 기한은?", "기한 초과 시 처리는?"]
        draft = requirements.model_draft(json.dumps(content))
        self.assertEqual(draft["open_questions"], ["보관 기한은?", "기한 초과 시 처리는?"])
        self.assertEqual(draft["out_of_scope"], content["out_of_scope"])


class RequirementsTests(unittest.TestCase):
    def setUp(self):
        wiring.initialize(connect)
        with connect() as db:
            db.execute("TRUNCATE requirement_approval, requirement_draft, interview_turn, interview_project RESTART IDENTITY CASCADE")
        self.project = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="초안 검증"))["id"]
        self.other = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="별도 프로젝트"))["id"]
        with patch.object(model, "generate", return_value="예외 처리도 알려주세요."):
            self.turn = interview.send_turn(self.project, interview.TurnInput(request_id=uuid4(), content="팀원은 본인 업무를 조회합니다."))

    def generate(self, project=None, request_id=None):
        return requirements.generate_draft(project or self.project, requirements.GenerateInput(request_id=request_id or uuid4()))

    def test_versions_sources_and_idempotency_are_immutable(self):
        request_id = uuid4()
        with patch.object(model, "generate", return_value=json.dumps(CONTENT)) as generate:
            first = self.generate(request_id=request_id)
            self.assertEqual(self.generate(request_id=request_id), first)
            generate.assert_called_once()
            self.assertEqual(generate.call_args.kwargs["max_tokens"], 4096)
            payload = json.loads(generate.call_args.args[0][0]["content"])
            self.assertEqual([t["sequence"] for t in payload["turns"]], [self.turn["sequence"]])
            self.assertEqual(first["content"]["requirements"][0]["id"], "REQ-001")
            self.assertEqual((first["schema_version"], first["version"], first["status"]), (1, 1, "completed"))
        with patch.object(model, "generate", return_value="새 질문"):
            interview.send_turn(self.project, interview.TurnInput(request_id=uuid4(), content="결제는 제외합니다."))
        with patch.object(model, "generate", return_value=json.dumps(CONTENT)):
            second = self.generate()
        self.assertEqual(second["version"], 2)
        self.assertEqual(len(second["source_turns"]), 2)
        self.assertEqual(requirements.get_draft(self.project, request_id), first)
        self.assertEqual([r["version"] for r in requirements.list_drafts(self.project)["drafts"]], [2, 1])
        wiring.initialize(connect)
        self.assertEqual(requirements.get_draft(self.project, request_id), first)

    def test_missing_malformed_and_extra_fields_fail_without_success_content(self):
        missing = copy.deepcopy(CONTENT)
        del missing["requirements"][0]["scenarios"][0]["expected"]
        extra = dict(CONTENT, approved=True)
        wrong_kind = copy.deepcopy(CONTENT)
        wrong_kind["requirements"][0]["scenarios"][0]["kind"] = "unknown"
        for answer in ("not JSON", json.dumps(missing), json.dumps(extra), json.dumps(wrong_kind)):
            with self.subTest(answer=answer), patch.object(model, "generate", return_value=answer):
                row = self.generate()
                self.assertEqual((row["status"], row["error"], row["content"]), ("failed", "invalid_document", None))

    def test_context_limit_is_rejected_without_truncation_or_model_call(self):
        with connect() as db:
            db.execute("UPDATE interview_turn SET content=%s, answer=%s WHERE sequence=%s", ("x" * 30000, "y" * 30001, self.turn["sequence"]))
        with patch.object(model, "generate") as generate:
            with self.assertRaises(HTTPException) as error:
                self.generate()
            self.assertEqual(error.exception.status_code, 409)
            generate.assert_not_called()
        self.assertEqual(requirements.list_drafts(self.project)["drafts"], [])

    def test_model_failure_is_recorded_and_not_automatically_retried(self):
        request_id = uuid4()
        with patch.object(model, "generate", side_effect=model.ModelError("unavailable")) as generate:
            first = self.generate(request_id=request_id)
            self.assertEqual(first["status"], "failed")
            self.assertEqual(self.generate(request_id=request_id), first)
            generate.assert_called_once()

    def test_empty_interview_and_cross_project_access_are_rejected(self):
        with patch.object(model, "generate", return_value=json.dumps(CONTENT)) as generate:
            with self.assertRaises(HTTPException) as error:
                self.generate(self.other)
            self.assertEqual(error.exception.status_code, 409)
            generate.assert_not_called()
            row = self.generate()
            with self.assertRaises(HTTPException) as error:
                self.generate(self.other, row["id"])
            self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(requirements.list_drafts(self.other)["drafts"], [])
        with self.assertRaises(HTTPException) as error:
            requirements.get_draft(self.other, row["id"])
        self.assertEqual(error.exception.status_code, 404)

    def test_failed_interview_is_excluded_and_unknowns_are_preserved(self):
        with patch.object(model, "generate", side_effect=model.ModelError("unavailable")):
            interview.send_turn(self.project, interview.TurnInput(request_id=uuid4(), content="실패한 질문"))
        incomplete = {"purpose": "미정", "roles": [], "in_scope": [], "out_of_scope": [], "requirements": [], "open_questions": ["누가 사용하나요?"]}
        with patch.object(model, "generate", return_value=json.dumps(incomplete)) as generate:
            row = self.generate()
            self.assertEqual(len(json.loads(generate.call_args.args[0][0]["content"])["turns"]), 1)
        self.assertEqual(row["content"], incomplete)

    def test_generation_lock_blocks_interview_creation_deletion_and_second_generation(self):
        started, finish = threading.Event(), threading.Event()
        results, failures = [], []

        def delayed(*args, **kwargs):
            started.set()
            if not finish.wait(10):
                raise AssertionError("test timed out")
            return json.dumps(CONTENT)

        def worker():
            try:
                results.append(self.generate())
            except Exception as error:
                failures.append(error)

        with patch.object(model, "generate", side_effect=delayed):
            thread = threading.Thread(target=worker)
            thread.start()
            try:
                self.assertTrue(started.wait(5))
                row = requirements.list_drafts(self.project)["drafts"][0]
                self.assertEqual(row["status"], "pending")
                self.assertEqual(requirements.get_draft(self.project, row["id"])["status"], "pending")
                for operation in (lambda: self.generate(),
                                  lambda: interview.send_turn(self.other, interview.TurnInput(request_id=uuid4(), content="질문")),
                                  lambda: interview.delete_project(self.project, interview.DeleteInput(title="초안 검증")),
                                  lambda: interview.create_project(interview.ProjectInput(request_id=uuid4(), title="새 프로젝트"))):
                    with self.assertRaises(HTTPException) as error:
                        operation()
                    self.assertEqual(error.exception.status_code, 409)
            finally:
                finish.set()
                thread.join(10)
        self.assertEqual(failures, [])
        self.assertEqual(results[0]["status"], "completed")

    def test_abandoned_generation_recovers_and_delete_removes_only_target(self):
        request_id = uuid4()
        with connect() as db:
            db.execute("""INSERT INTO requirement_draft(id, project_id, version, source_turns, status, model)
                VALUES (%s, %s, 1, '[]', 'pending', %s)""", (request_id, self.project, model.MODEL))
        self.assertEqual(requirements.list_drafts(self.project)["drafts"][0]["error"], "interrupted")
        with patch.object(model, "generate") as generate:
            self.assertEqual(self.generate(request_id=request_id)["status"], "failed")
            generate.assert_not_called()
        interview.delete_project(self.project, interview.DeleteInput(title="초안 검증"))
        self.assertEqual(interview.history(self.other)["turns"], [])
        with connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM requirement_draft").fetchone()[0], 0)
        with self.assertRaises(HTTPException) as error:
            requirements.list_drafts(self.project)
        self.assertEqual(error.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()


class StabilityTests(unittest.TestCase):
    def test_gap_requires_customer_quotes_and_preserves_open_questions(self):
        draft = copy.deepcopy(CONTENT)
        extra = dict(kind="exception", steps=["권한 없이 조회"], expected="접근 거부")
        turns = [{"content": "권한 없이 조회 시 접근 거부"}]
        requirements.merge_gap(draft, 0, extra, turns)
        requirements.merge_gap(draft, 0, extra, turns)
        requirements.merge_gap(draft, 0, dict(extra, kind="permission", expected="모두 허용"), turns)
        assert draft["requirements"][0]["scenarios"] == CONTENT["requirements"][0]["scenarios"] + [extra]
        assert draft["open_questions"] == CONTENT["open_questions"]
