"""Real database transitions and code/test/approval/repair boundaries."""

import copy
import json
import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, HTTPException
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from dev_agent.engines.development.generation import code_model
from dev_agent.engines.development.generation import service as generation
from dev_agent.engines.development.execution import execution_feedback
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.platform.models import model
from dev_agent.engines.requirements.specification import service as requirements
from dev_agent.engines.qa.verification import service as verification
from dev_agent.engines.qa.verification import verification_model
from dev_agent.engines.qa.verification import verification_plan
from dev_agent.main import connect
from tests.fixtures.verification_fixture import FILES, FIXED_FILES, IMPLEMENTATION, PLAN, content, observations


class VerificationTests(unittest.TestCase):
    def setUp(self):
        interview.initialize(connect)
        with connect() as db:
            db.execute("TRUNCATE execution_run,generated_check,code_generation,requirement_approval,requirement_draft,interview_turn,interview_project RESTART IDENTITY CASCADE")
        self.project = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="독립 검증"))["id"]
        self.other = interview.create_project(interview.ProjectInput(request_id=uuid4(), title="다른 프로젝트"))["id"]
        with patch.object(model, "generate", return_value="확인"):
            interview.send_turn(self.project, interview.TurnInput(request_id=uuid4(), content="메모 HTTP API 계약"))
        with patch.object(model, "generate", return_value=json.dumps(content())):
            self.document = requirements.generate_draft(self.project, requirements.GenerateInput(request_id=uuid4()))
        requirements.approve_draft(self.project, self.document["id"], requirements.ApprovalInput(version=1, confirmed=True))
        self.generation = self.generate()
        self.session_id = uuid4()

    def tearDown(self):
        with interview.connection() as db:
            db.execute("UPDATE verification_session SET status='held',error='test_cleanup' WHERE status=ANY(%s)", (list(verification.ACTIVE),))
            verification.recover(db)

    def generate(self):
        request = uuid4()
        generation.start(self.project, generation.GenerateInput(request_id=request, document_id=self.document["id"], version=1), BackgroundTasks())
        with patch.object(code_model, "generate_artifact", return_value=(FILES, IMPLEMENTATION)):
            generation.generate_in_background(request)
        return request

    def reserve(self):
        return verification.reserve(self.project, self.generation, verification.ReserveInput(request_id=self.session_id))

    def test_model_preparation_failure_holds_queue_without_consuming_attempt(self):
        self.reserve()
        verification.hold_queued(self.session_id)
        with interview.connection() as db:
            row = db.execute("SELECT status,error,token FROM verification_session WHERE id=%s", (self.session_id,)).fetchone()
            attempts = db.execute("SELECT count(*) AS count FROM verification_attempt WHERE session_id=%s", (self.session_id,)).fetchone()
            repairs = db.execute("SELECT count(*) AS count FROM verification_repair WHERE session_id=%s", (self.session_id,)).fetchone()
        self.assertEqual((row["status"], row["error"], row["token"]), ("held", "model_preparation_failed", None))
        self.assertEqual((attempts["count"], repairs["count"]), (0, 0))

    def prepare(self):
        claim = verification.claim(self.session_id)
        token = UUID(claim["token"])
        with patch.object(verification_model, "generate", return_value=copy.deepcopy(PLAN)):
            manifest = verification.prepare(self.session_id, token)
        return token, manifest

    def evidence(self, token, manifest, failing=False):
        return {"attempt_id": manifest["attempt_id"], "generation_id": str(manifest["generation"]["id"]),
                "files_sha256": manifest["generation"]["files_sha256"], "plan_sha256": manifest["plan_sha256"],
                "exit_code": 0, "log": "HTTP observer executed", "observations": observations(failing=failing)}

    def denied(self, operation):
        with self.assertRaises((HTTPException, ValueError)):
            operation()

    def test_operator_revision_rechecks_the_fixed_plan_and_preserves_exhausted_history(self):
        self.reserve()
        token, manifest = self.prepare()
        failing = self.evidence(token, manifest, True)
        with interview.connection() as db:
            db.execute("""INSERT INTO verification_issue (document_id,scenario_id,attempts,report)
                VALUES (%s,%s,3,%s)""", (self.document["id"], PLAN["cases"][1]["id"], Jsonb({})))
        self.assertEqual(verification.finish(self.session_id, token, failing)["status"], "held")
        prior = verification.detail(self.project, self.generation, self.session_id)
        source = generation.get_generation(self.project, self.generation)

        request = verification.OperatorRevisionInput(request_id=uuid4(), note="Reviewed the handler response",
                                                     changes={"app.py": FIXED_FILES["app.py"]})
        register = verification.register_operator_revision
        self.denied(lambda: register(self.session_id, uuid4(), request))
        self.denied(lambda: register(self.session_id, self.generation,
                                     request.model_copy(update={"changes": {"app.py": FILES["app.py"]}})))
        self.denied(lambda: register(self.session_id, self.generation,
                                     request.model_copy(update={"changes": {"../extra.py": "pass"}})))
        queued = register(self.session_id, self.generation, request)
        self.assertEqual(queued["status"], "queued")
        self.assertEqual(queued["plan_sha256"], manifest["plan_sha256"])
        self.assertEqual(queued["operator_revision"]["source_session_id"], str(self.session_id))
        self.assertEqual(register(self.session_id, self.generation, request), queued)
        self.denied(lambda: register(self.session_id, self.generation,
                                     request.model_copy(update={"note": "Conflicting request"})))

        new_id = request.request_id
        new_token = UUID(verification.claim(new_id)["token"])
        with patch.object(verification_model, "generate", side_effect=AssertionError("Fixed plan already exists")):
            candidate = verification.prepare(new_id, new_token)
        self.assertEqual(candidate["generation"]["parent_generation_id"], self.generation)
        self.assertEqual(candidate["generation"]["document"], source["document"])
        self.assertEqual(candidate["generation"]["model"], "operator")
        self.assertEqual(candidate["plan"], manifest["plan"])
        self.denied(lambda: verification.finish(new_id, new_token, failing))
        self.assertEqual(verification.finish(new_id, new_token, self.evidence(new_token, candidate))["status"], "passed")
        self.assertEqual(generation.get_generation(self.project, self.generation), source)
        old = verification.detail(self.project, self.generation, self.session_id)
        for key in ("status", "error", "attempts", "repairs"):
            self.assertEqual(old[key], prior[key])
        with interview.connection() as db:
            issue = db.execute("SELECT attempts,resolved FROM verification_issue WHERE document_id=%s",
                               (self.document["id"],)).fetchone()
            self.assertEqual(issue, {"attempts": 3, "resolved": True})
        self.denied(lambda: register(self.session_id, self.generation, request.model_copy(update={"request_id": uuid4()})))

    def test_real_failure_report_repair_new_version_and_unchanged_test_reverification(self):
        self.reserve()
        token, manifest = self.prepare()
        self.assertNotEqual(manifest["attempt_id"], str(token))
        self.assertNotIn(str(token), json.dumps(verification.detail(self.project, self.generation, self.session_id), default=str))
        result = verification.finish(self.session_id, token, self.evidence(token, manifest, True))
        self.assertEqual(result["status"], "repair_queued")
        defect = result["results"][1]["defect"]
        self.assertEqual(defect["generation_id"], str(self.generation))
        self.assertEqual(defect["expected"], "HTTP 400, application/json, {}")
        self.assertEqual(defect["actual"][0]["content_type"], "text/html")
        self.assertEqual(defect["test_version"], manifest["plan_sha256"])
        token2 = UUID(verification.claim(self.session_id)["token"])
        with patch.object(code_model, "repair_artifact", return_value=(FIXED_FILES, IMPLEMENTATION)) as client:
            verification.repair(self.session_id, token2)
            self.assertEqual(client.call_args.args[3][0]["reproduction"],
                             verification_plan.materialize_case(PLAN["cases"][1], sampled=True)["steps"])
        token3, manifest2 = self.prepare()
        self.assertNotEqual(manifest2["generation"]["id"], self.generation)
        self.assertEqual(manifest2["generation"]["parent_generation_id"], self.generation)
        self.assertEqual(manifest2["plan_sha256"], manifest["plan_sha256"])
        self.assertEqual(verification.finish(self.session_id, token3, self.evidence(token3, manifest2))["status"], "passed")
        detail = verification.detail(self.project, self.generation, self.session_id)
        self.assertTrue(detail["current"])
        self.assertFalse(detail["requirements_fulfilled"])
        self.assertEqual(len(detail["attempts"]), 2)
        self.assertEqual(detail["repairs"][0]["issue_counts"], {"REQ-001:2": 1})
        interview.initialize(connect)
        self.assertEqual(verification.detail(self.project, self.generation, self.session_id), detail)

    def test_third_failed_repair_holds_and_fourth_is_blocked_even_new_session(self):
        self.reserve()
        for index in range(4):
            token, manifest = self.prepare()
            result = verification.finish(self.session_id, token, self.evidence(token, manifest, True))
            if index == 3:
                self.assertEqual(result["status"], "held")
                break
            repair_token = UUID(verification.claim(self.session_id)["token"])
            files = {**FILES, "app.py": FILES["app.py"] + f"\n# attempt {index}\n"}
            with patch.object(code_model, "repair_artifact", return_value=(files, IMPLEMENTATION)):
                verification.repair(self.session_id, repair_token)
        self.denied(lambda: verification.claim(self.session_id))
        detail = verification.detail(self.project, self.generation, self.session_id)
        self.assertEqual(detail["error"], "repair_limit")
        self.assertIn("운영자", detail["help"])
        self.assertEqual(len(detail["repairs"]), 3)
        # A manually generated new code version does not reset the same approved problem's counter.
        self.generation = self.generate()
        self.session_id = uuid4()
        self.reserve()
        token, manifest = self.prepare()
        self.assertEqual(verification.finish(self.session_id, token, self.evidence(token, manifest, True))["status"], "held")
        self.denied(lambda: verification.claim(self.session_id))

    def test_build_regression_cannot_open_a_new_budget_for_an_unresolved_repair(self):
        self.reserve()
        token, manifest = self.prepare()
        self.assertEqual(verification.finish(self.session_id, token, self.evidence(token, manifest, True))["status"],
                         "repair_queued")
        for index in range(3):
            repair_token = UUID(verification.claim(self.session_id)["token"])
            files = {**FILES, "app.py": FILES["app.py"] + f"\n# broken version {index}\n"}
            with patch.object(code_model, "repair_artifact", return_value=(files, IMPLEMENTATION)) as client:
                verification.repair(self.session_id, repair_token)
                self.assertEqual([issue["scenario_id"] for issue in client.call_args.args[3]],
                                 ["REQ-001:2"] if index == 0 else ["execution"])
            token, _ = self.prepare()
            run = execution_feedback.begin(self.session_id, token)["execution"]
            result = execution_feedback.finish(self.session_id, token, {
                "run_id": run["id"], "stage": "build", "exit_code": 1, "log": "Synthetic build failure",
            })
            self.assertEqual(result["status"], "held" if index == 2 else "repair_queued")
        detail = verification.detail(self.project, self.generation, self.session_id)
        self.assertEqual(detail["error"], "repair_limit")
        self.assertEqual([attempt["issue_counts"]["REQ-001:2"] for attempt in detail["repairs"]], [1, 2, 3])
        self.denied(lambda: verification.claim(self.session_id))

    def test_repair_rejects_files_already_failed_by_the_same_fixed_plan(self):
        self.reserve()
        token, manifest = self.prepare()
        verification.finish(self.session_id, token, self.evidence(token, manifest, True))
        repair_token = UUID(verification.claim(self.session_id)["token"])
        changed = {**FILES, "app.py": FILES["app.py"] + "\n# different code\n"}
        with patch.object(code_model, "repair_artifact", return_value=(changed, IMPLEMENTATION)):
            verification.repair(self.session_id, repair_token)
        token, manifest = self.prepare()
        verification.finish(self.session_id, token, self.evidence(token, manifest, True))
        repair_token = UUID(verification.claim(self.session_id)["token"])
        with patch.object(code_model, "repair_artifact", return_value=(FILES, IMPLEMENTATION)):
            with self.assertRaisesRegex(ValueError, "repair_repeated_failed_files"):
                verification.repair(self.session_id, repair_token)
        verification.hold(self.session_id, repair_token, "repair_repeated_failed_files")
        detail = verification.detail(self.project, self.generation, self.session_id)
        self.assertEqual(detail["error"], "repair_repeated_failed_files")
        self.assertEqual(len(detail["attempts"]), 2)
        self.assertEqual(len(detail["repairs"]), 2)

    def test_unexecuted_wrong_hash_previous_version_or_claim_cannot_pass(self):
        self.reserve()
        token, manifest = self.prepare()
        for field, value in (("attempt_id", str(uuid4())), ("generation_id", str(uuid4())),
                             ("plan_sha256", "old"), ("files_sha256", {}), ("observations", {"cases": []})):
            evidence = self.evidence(token, manifest)
            evidence[field] = value
            self.denied(lambda: verification.finish(self.session_id, token, evidence))
        self.denied(lambda: verification.finish(self.session_id, uuid4(), self.evidence(token, manifest)))
        self.assertEqual(verification.detail(self.project, self.generation, self.session_id)["status"], "running")
        evidence = self.evidence(token, manifest)
        evidence["observations"]["cases"][0]["responses"][0]["passed"] = True
        self.denied(lambda: verification.finish(self.session_id, token, evidence))

    def test_same_request_global_slot_cancel_and_project_boundary(self):
        row = self.reserve()
        self.assertEqual(self.reserve(), row)
        self.assertNotIn("token", row)
        self.denied(lambda: interview.create_project(interview.ProjectInput(request_id=uuid4(), title="차단")))
        self.denied(lambda: verification.detail(self.other, self.generation, self.session_id))
        verification.cancel(self.project, self.generation, self.session_id)
        self.denied(lambda: verification.claim(self.session_id))
        old = self.session_id
        self.session_id = uuid4()
        self.assertNotEqual(self.reserve()["id"], old)
        with self.assertRaises(ValidationError):
            verification.ReserveInput(request_id=uuid4(), passed=True)

    def test_stale_approval_and_expired_worker_are_held(self):
        self.reserve()
        token, manifest = self.prepare()
        with connect() as db:
            db.execute("DELETE FROM requirement_approval WHERE document_id=%s", (self.document["id"],))
        self.denied(lambda: verification.finish(self.session_id, token, self.evidence(token, manifest)))
        with connect() as db:
            db.execute("UPDATE verification_session SET lease_until=now()-interval '1 second' WHERE id=%s", (self.session_id,))
        detail = verification.detail(self.project, self.generation, self.session_id)
        self.assertEqual((detail["status"], detail["error"], detail["current"]), ("held", "worker_timeout", False))
        self.denied(lambda: verification.prepare(self.session_id, token))

    def test_prior_completed_result_becomes_stale_after_new_generation(self):
        self.reserve()
        token, manifest = self.prepare()
        verification.finish(self.session_id, token, self.evidence(token, manifest))
        self.generate()
        self.assertFalse(verification.detail(self.project, self.generation, self.session_id)["current"])
        self.session_id = uuid4()
        self.denied(self.reserve)

    def test_new_verification_reuses_approved_criteria_without_another_model_plan(self):
        self.reserve()
        token, manifest = self.prepare()
        verification.finish(self.session_id, token, self.evidence(token, manifest))
        self.session_id = uuid4()
        self.assertEqual(self.reserve()["plan_sha256"], manifest["plan_sha256"])
        token = UUID(verification.claim(self.session_id)["token"])
        with patch.object(verification_model, "generate") as client:
            self.assertEqual(verification.prepare(self.session_id, token)["plan"], PLAN)
            client.assert_not_called()

    def test_obsolete_plan_conflicting_with_approval_is_preserved_but_not_reused(self):
        self.reserve()
        token, manifest = self.prepare()
        verification.hold(self.session_id, token, 'operator_review')
        invalid = copy.deepcopy(PLAN)
        invalid['cases'][2]['steps'][0]['expected']['status'] = 404
        from psycopg.types.json import Jsonb
        with connect() as db:
            db.execute('UPDATE verification_session SET plan=%s,plan_sha256=%s WHERE id=%s',
                       (Jsonb(invalid), verification_plan.digest(invalid), self.session_id))
        self.assertFalse(verification.detail(self.project, self.generation, self.session_id)['current'])
        self.session_id = uuid4()
        self.assertIsNone(self.reserve()['plan'])

    def test_timeout_during_repair_preserves_count_and_marks_child_failed(self):
        self.reserve()
        token, manifest = self.prepare()
        verification.finish(self.session_id, token, self.evidence(token, manifest, True))
        repair_token = UUID(verification.claim(self.session_id)["token"])
        with connect() as db:
            db.execute("UPDATE verification_session SET lease_until=now()-interval '1 second' WHERE id=%s", (self.session_id,))
        detail = verification.detail(self.project, self.generation, self.session_id)
        self.assertEqual(detail["repairs"][0]["status"], "failed")
        self.assertEqual(detail["repairs"][0]["issue_counts"], {"REQ-001:2": 1})
        child = generation.get_generation(self.project, detail["repairs"][0]["generation_id"])
        self.assertEqual(child["status"], "failed")
        self.denied(lambda: verification.repair(self.session_id, repair_token))

    def test_frozen_plan_is_not_regenerated_and_incomplete_coverage_is_rejected(self):
        self.reserve()
        token, manifest = self.prepare()
        with patch.object(verification_model, "generate") as client:
            self.assertEqual(verification.prepare(self.session_id, token)["plan"], PLAN)
            client.assert_not_called()
        for change in (lambda p: p["cases"].pop(), lambda p: p["cases"].append(p["cases"][0]),
                       lambda p: p["cases"][2]["steps"][0]["expected"].update(status=200),
                       lambda p: p["cases"][2]["steps"][0]["expected"].update(status=404),
                       lambda p: p["cases"][0]["steps"][0].update(path="http://8.8.8.8")):
            plan = copy.deepcopy(PLAN)
            change(plan)
            self.denied(lambda: verification_plan.validate(plan, manifest["generation"]["document"]))


def coverage_responses(plan, document):
    responses=[]
    for case,scenario in zip(plan['cases'],verification_plan.scenarios(document).values()):
        value=copy.deepcopy(case)
        value['coverage']=[{'source_step':i,'request_indices':[min(i,len(case['steps']))],
                           'rationale':'승인 절차와 해당 요청의 기대 응답 연결'}
                          for i in range(1,len(scenario['steps'])+1)]
        responses.extend([value,{'issues':[]}])
    return responses


class VerifierContextTests(unittest.TestCase):
    def test_sample_text_materialization_preserves_legacy_and_exact_boundary(self):
        case = copy.deepcopy(PLAN['cases'][1])
        case['steps'][0]['body']['title'] = {'$sample_text': 101}
        self.assertEqual(len(verification_plan.materialize_case(case, sampled=True)['steps'][0]['body']['title']), 101)
        self.assertIsInstance(verification_plan.materialize_case(case, sampled=False)['steps'][0]['body']['title'], dict)
        for length in (True, 0, 10000, '101'):
            with self.assertRaises(ValueError):
                verification_plan.materialize_body({'$sample_text': length})
        document = {'content': content()}
        document['content']['requirements'][0]['id'] = 'REQ-001'
        document['content']['requirements'][0]['scenarios'][1]['steps'].append('101자 제목 등록')
        plan = copy.deepcopy(PLAN)
        plan['schema_version'] = 2
        plan['cases'][1]['steps'].append(case['steps'][0])
        verification_plan.validate(plan, document)

    def test_explicit_boundary_omission_and_unapproved_denial_are_rejected(self):
        document = {"content": content()}
        document["content"]["requirements"][0]["id"] = "REQ-001"
        document["content"]["requirements"][0]["scenarios"][1]["steps"].append("101자 제목 등록")
        missing = copy.deepcopy(PLAN)
        missing['cases'][1]['steps'] = missing['cases'][1]['steps'][:1]
        with self.assertRaisesRegex(ValueError, '101-character'):
            verification_plan.validate(missing, document)
        plan = copy.deepcopy(PLAN)
        boundary = copy.deepcopy(plan["cases"][1]["steps"][0])
        boundary["body"]["title"] = 'x' * 101
        plan["cases"][1]["steps"].append(boundary)
        verification_plan.validate(plan, document)
        with patch.object(code_model, 'request_json', side_effect=coverage_responses(plan,document)) as client:
            verification_model.generate(document)
        self.assertEqual(client.call_args_list[2].args[1]['boundary_samples']['101'], {'$sample_text': 101})
        plan["cases"][2]["steps"][0]["expected"]["status"] = 404
        with self.assertRaisesRegex(ValueError, 'approved direct API'):
            verification_plan.validate(plan, document)

    def test_verifier_receives_only_document_and_fresh_role_instructions(self):
        document = {"content": content()}
        document["content"]["requirements"][0]["id"] = "REQ-001"
        with patch.object(code_model, "request_json", side_effect=coverage_responses(PLAN,document)) as client:
            result=verification_model.generate(document)
            self.assertEqual(result["schema_version"],4)
            self.assertEqual([c["steps"] for c in result["cases"]],[c["steps"] for c in PLAN["cases"]])
        self.assertEqual(client.call_count, 6)
        for index, call in enumerate(client.call_args_list[::2]):
            self.assertEqual(call.args[0], verification_model.PROMPT + verification_model.COVERAGE_PROMPT)
            self.assertEqual(call.args[1]["document"], document)
            self.assertEqual(call.args[1]["scenario_id"], PLAN["cases"][index]["id"])
        schema = verification_model.output_schema(document)
        self.assertEqual(schema['$defs']['Case']['properties']['id']['enum'], ['REQ-001:1', 'REQ-001:2', 'REQ-001:3'])
        self.assertEqual(schema['anyOf'][0]['properties']['cases']['minItems'], 3)
        cases = schema['anyOf'][0]['properties']['cases']['prefixItems']
        self.assertEqual([case['properties']['id']['const'] for case in cases], ['REQ-001:1', 'REQ-001:2', 'REQ-001:3'])
        self.assertIn('permission', cases[2]['description'])
        choices = cases[2]['properties']['steps']['anyOf']
        self.assertEqual(len(choices), 20)
        for index, choice in enumerate(choices):
            self.assertEqual(len(choice['prefixItems']), index + 1)
            self.assertEqual(choice['maxItems'], 20)
            self.assertEqual(choice['prefixItems'][-1]['properties']['expected']['properties']['status']['enum'], [401])
        self.assertIn('error', schema['anyOf'][1]['required'])
        self.assertNotEqual(verification_model.PROMPT, code_model.REPAIR_PROMPT)
        with patch.object(code_model, "request_json", return_value={"error": "명세 추가 필요"}):
            with self.assertRaises(model.ModelError):
                verification_model.generate(document)
        with patch.object(code_model, 'request_json', return_value={'private_marker': 'must_not_leak'}):
            with self.assertRaises(model.ModelError) as caught:
                verification_model.generate(document)
        self.assertIn('location', str(caught.exception))
        self.assertNotIn('must_not_leak', str(caught.exception))


class ApprovedContractTests(unittest.TestCase):
    def document(self):
        from tests.fixtures.verification_fixture import contract_content
        return {"document_id": str(uuid4()), "version": 1,
                "content": requirements.validate_content(json.dumps(contract_content()))}

    def test_exact_approved_contract_and_model_cannot_change_requests(self):
        document = self.document()
        plan = verification_plan.approved_plan(document)
        verification_plan.validate(plan, document)
        with patch.object(code_model, "request_json", side_effect=[
                {"check_ids": [check["id"] for check in scenario["http_checks"]]}
                for scenario in document["content"]["requirements"][0]["scenarios"]]):
            self.assertEqual(verification_model.generate(document), plan)
        for mutate in (lambda p: p["cases"][1]["steps"].pop(),
                       lambda p: p["cases"][2]["steps"][0]["expected"].update(status=404),
                       lambda p: p["cases"][1]["steps"][1]["body"].update(title="wrong length"),
                       lambda p: p.update(contract_sha256="old")):
            changed = copy.deepcopy(plan)
            mutate(changed)
            with self.assertRaises(ValueError):
                verification_plan.validate(changed, document)
        with patch.object(code_model, "request_json", return_value={"check_ids": []}):
            with self.assertRaises(model.ModelError):
                verification_model.generate(document)
        numeric = copy.deepcopy(document)
        numeric["content"]["requirements"][0]["scenarios"][0]["http_checks"][0]["request"]["expected"]["body"] = {"value": 1}
        altered = copy.deepcopy(verification_plan.approved_plan(numeric))
        altered["cases"][0]["steps"][0]["expected"]["body"] = {"value": True}
        with self.assertRaises(ValueError):
            verification_plan.validate(altered, numeric)
        changed_document = copy.deepcopy(document)
        changed_document["version"] = 2
        with self.assertRaises(ValueError):
            verification_plan.validate(plan, changed_document)

    def test_invalid_sources_duplicate_ids_and_partial_contract(self):
        from tests.fixtures.verification_fixture import contract_content
        for change in (lambda c: c["requirements"][0]["scenarios"][0]["http_checks"][0].update(source="invented"),
                       lambda c: c["requirements"][0]["scenarios"][1]["http_checks"][1].update(id="check-1")):
            content = contract_content()
            change(content)
            with self.assertRaises(model.ModelError):
                requirements.validate_content(json.dumps(content))
        document = self.document()
        document["content"]["requirements"][0]["scenarios"][1].pop("http_checks")
        with self.assertRaises(ValueError):
            verification_plan.approved_plan(document)
