"""Final confirmation never substitutes for a current independent verification."""
import io
import json
import unittest
import zipfile
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi import HTTPException
from dev_agent.engines.development.generation import code_model
from dev_agent.engines.qa.delivery import service as delivery
from dev_agent.engines.development.execution import service as execution
from dev_agent.engines.development.generation import service as generation
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.engines.qa.verification import service as verification
from dev_agent.main import connect, wiring
from dev_agent.platform.models.model import ModelError
import tests.unit.qa.test_verification as test_verification


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.fixture=test_verification.VerificationTests('test_model_preparation_failure_holds_queue_without_consuming_attempt')
        self.fixture.setUp()
        self.project=self.fixture.project
        self.generation=self.fixture.generation

    def tearDown(self):
        self.fixture.tearDown()

    def denied(self, operation):
        with self.assertRaises(HTTPException) as caught:
            operation()
        self.assertEqual(caught.exception.status_code,409)

    @patch.dict(delivery.os.environ, {"QA_NEXT_ACTIVE": "1"})
    def test_activity_covers_preflight_repair_revision_and_followup(self):
        from fastapi import Response
        from dev_agent.platform.shared import database
        from dev_agent.engines.qa.next import routes, worker
        from tests.fixtures.verification_fixture import FIXED_FILES, IMPLEMENTATION

        def status():
            return routes.activity(Response())["status"]

        def finish(gid, exit_code):
            run = execution.list_runs(self.project, gid)["runs"][0]
            claim = execution.claim(run["id"])
            execution.update(run["id"], UUID(claim["execution"]["token"]), "tests", "same evidence", exit_code)

        routes.initialize()
        original = routes.enqueue(routes.Start(generation_id=self.generation))
        finish(self.generation, 1)
        finish(self.generation, 1)
        self.assertEqual(routes.detail(UUID(original["id"]))["status"], "held")
        self.assertEqual(status(), "busy")
        auth = worker.handle("claim", {})
        self.assertEqual(status(), "busy")
        with patch.object(code_model, "repair_artifact", return_value=(FIXED_FILES, IMPLEMENTATION)):
            worker.handle("prepare", auth)
        revision = UUID(routes.detail(UUID(auth["id"]))["result_generation_id"])
        self.assertEqual(status(), "busy")
        finish(revision, 0)
        self.assertEqual(status(), "busy")
        followup = worker.handle("claim", {})
        routes.control(UUID(followup["id"]), "pause")
        self.assertEqual(status(), "busy")
        routes.control(UUID(followup["id"]), "stop")
        with database.connection() as writer:
            database.acquire(writer)
            self.assertEqual(status(), "busy")
        self.assertEqual(status(), "idle")

    @patch.dict(delivery.os.environ, {"QA_NEXT_ACTIVE": "1"})
    def test_next_handoff(self):
        from dev_agent.engines.qa.next import routes, worker
        from tests.fixtures.verification_fixture import FIXED_FILES, IMPLEMENTATION

        routes.initialize()
        self.denied(self.fixture.reserve)
        old = self.generation
        preview, token = self.preview()
        report = self.feedback(preview, note="GET /notes returns HTTP 500")
        self.denied(lambda: delivery.submit_feedback(self.project, old, report))
        delivery.worker("observed", preview["id"], token)
        for _ in range(2):
            delivery.submit_feedback(self.project, old, report)
        queued, = routes.runs(old)
        feedback, = delivery.review(self.project, old)["feedback"]
        self.assertEqual(str(feedback["run_id"]), queued["id"])
        self.assertEqual(feedback["verification_status"], "queued")
        self.assertIsNone(worker.handle("claim", {}))
        preflight = execution.list_runs(self.project, self.generation)["runs"][0]
        trial = execution.claim(preflight["id"])
        execution.update(preflight["id"], UUID(trial["execution"]["token"]), "tests", "Synthetic execution", 0)
        auth = worker.handle("claim", {})
        self.assertEqual(auth["id"], queued["id"])
        cases = self.fixture.document["content"]["requirements"][0]["scenarios"]
        proposal = []
        for number, case in enumerate(cases, 1):
            for step, action in enumerate(case["steps"], 1):
                item = dict(case=f"REQ-001:{number}", source_step=step, engine="api", action=action,
                            expected=case["expected"])
                if not case.get("http_checks"):
                    item.update(method="POST" if number == 2 else "GET", path="/notes",
                                status_code=[200, 400, 401][number-1])
                    if number == 1:
                        item["assertions"] = {"$.count": 0}
                proposal.append(item)
        assessment = {"decision": "reproduce", "scenario_id": "REQ-001:1", "step": 1}
        with patch.object(worker, "plan_text", return_value=json.dumps(proposal)), \
                patch.object(code_model, "request_json", return_value=assessment):
            prepared = worker.handle("prepare", auth)
        auth["build"] = prepared["build"]
        first = prepared["plan"][0]["id"]
        for repeat in [False, True]:
            worker.handle("step", dict(auth, step=first, repeat=repeat, status="failed", actual="HTTP 500"))
        with patch.object(code_model, "repair_artifact", side_effect=ModelError("invalid_generated_files")):
            self.assertTrue(worker.handle("repair", auth)["retry_revision"])
        with patch.object(code_model, "repair_artifact", return_value=(FIXED_FILES, IMPLEMENTATION)):
            auth["build"] = worker.handle("repair", auth)["build"]
        for spec in prepared["plan"]:
            worker.handle("step", dict(auth, step=spec["id"], repeat=False,
                                       status="passed", actual="synthetic evidence"))
        self.assertTrue(worker.handle("finish", auth))
        self.generation = UUID(routes.runs(old)[0]["result_generation_id"])
        self.assertNotEqual(old, self.generation)
        self.assertEqual(routes.runs(self.generation)[0]["id"], auth["id"])
        self.assertEqual(generation.get_generation(self.project, self.generation)["files"], FIXED_FILES)
        self.assertTrue(delivery.review(self.project, self.generation)["blockers"])
        with interview.connection() as db:
            attempts = db.execute("SELECT attempts FROM qa_next_budget WHERE generation_id=%s",
                                  (self.generation,)).fetchone()
            self.assertEqual(attempts["attempts"], 2)  # Rejected output and accepted revision.
        run = execution.list_runs(self.project, self.generation)["runs"][0]
        claim = execution.claim(run["id"])
        execution.update(run["id"], UUID(claim["execution"]["token"]), "tests", "Synthetic execution", 0)
        self.denied(lambda: routes.enqueue(routes.Start(generation_id=old)))
        review = delivery.review(self.project, self.generation)
        self.assertEqual(str(review["verification_id"]), auth["id"])
        self.assertEqual(review["feedback"][0]["fixed_generation_id"], self.generation)
        self.assertFalse(review["can_download"])
        self.denied(lambda: delivery.bundle(self.project, self.generation))
        preview, token = self.preview()
        delivery.worker("observed", preview["id"], token)
        approval = self.approval(preview).model_copy(update={"verification_id": UUID(auth["id"])})
        self.denied(lambda: delivery.approve(self.project, self.generation, self.approval(preview)))
        delivery.approve(self.project, self.generation, approval)
        with zipfile.ZipFile(io.BytesIO(delivery.bundle(self.project, self.generation).body)) as archive:
            self.assertEqual(archive.read("app/app.py").decode(), FIXED_FILES["app.py"])
            self.assertEqual(json.loads(archive.read("verification.json"))["id"], auth["id"])
        with interview.connection() as db:
            db.execute("UPDATE qa_next_run SET steps='[]' WHERE id=%s", (auth["id"],))
        self.denied(lambda: delivery.bundle(self.project, self.generation))

        unmatched = self.feedback(preview, request_id=uuid4())
        delivery.submit_feedback(self.project, self.generation, unmatched)
        self.assertIsNone(worker.handle("claim", {}))
        preflight = execution.list_runs(self.project, self.generation)["runs"][0]
        trial = execution.claim(preflight["id"])
        execution.update(preflight["id"], UUID(trial["execution"]["token"]), "tests", "Synthetic execution", 0)
        auth = worker.handle("claim", {})
        with patch.object(worker, "plan_text", return_value=json.dumps(proposal)), \
                patch.object(code_model, "request_json", return_value={**assessment, "decision": "unmapped"}):
            auth["build"] = worker.handle("prepare", auth)["build"]
        for repeat in [False, True]:
            worker.handle("step", dict(auth, step=first, repeat=repeat, status="failed", actual="HTTP 500"))
        with patch.object(code_model, "repair_artifact") as repair:
            self.assertTrue(worker.handle("repair", auth)["limit"])
            repair.assert_not_called()
        worker.handle("finish", auth)
        self.assertEqual(routes.runs(self.generation)[0]["status"], "held")
        project = interview.history(self.project)["project"]
        self.denied(lambda: interview.delete_project(self.project, interview.DeleteInput(title=project["title"])))
        self.assertTrue(routes.runs(old))

    def verified(self):
        self.fixture.reserve()
        token,manifest=self.fixture.prepare()
        verification.finish(self.fixture.session_id,token,self.fixture.evidence(token,manifest))
        run=execution.reserve(self.project,self.generation,execution.RunInput(request_id=uuid4()))
        claim=execution.claim(run['id'])
        execution.update(run['id'],UUID(claim['execution']['token']),'tests','Synthetic build, startup and test evidence',0)

    def preview(self):
        request=delivery.Request(request_id=uuid4())
        row=delivery.reserve_preview(self.project,self.generation,request)
        claim=delivery.worker('claim',row['id'])
        token=UUID(claim['preview']['token'])
        delivery.worker('ready',row['id'],token,{'port':18089})
        return row,token

    def test_tailnet_requires_a_session_hostname_on_ready(self):
        row = delivery.reserve_preview(self.project, self.generation, delivery.Request(request_id=uuid4()))
        claim = delivery.worker('claim', row['id'])
        token = UUID(claim['preview']['token'])
        hostname = f'preview-{uuid4().hex}.test'
        with self.assertRaises(ValueError):
            delivery.worker('ready', row['id'], token, {'port': 18089, 'hostname': hostname})
        with patch.dict(delivery.os.environ, {'PREVIEW_TAILNET_CLIENTS': '100.64.0.2'}):
            for invalid in (None, 'example.test', hostname.replace('.test', '.localhost')):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    delivery.worker('ready', row['id'], token, {'port': 18089, 'hostname': invalid})
            delivery.worker('ready', row['id'], token, {'port': 18089, 'hostname': hostname})
        state = delivery.review(self.project, self.generation)
        self.assertEqual(state['previews'][0]['hostname'], hostname)

    def approval(self,preview):
        source=generation.get_generation(self.project,self.generation)
        return delivery.Approval(request_id=uuid4(),preview_id=preview['id'],
            verification_id=self.fixture.session_id,confirmed=True,observations=[
                delivery.Observation(scenario_id=identifier,passed=True,note='실제 조작 결과 일치')
                for identifier in delivery.verification_plan.scenarios(source['document'])])

    def feedback(self, preview, **changes):
        data = delivery.Feedback(request_id=self.fixture.session_id, preview_id=preview['id'],
                                 kind='defect', note='빈 제목에 HTML 오류가 표시됩니다.')
        return data.model_copy(update=changes)

    def test_preview_observation_is_version_bound_and_does_not_approve_delivery(self):
        preview, token = self.preview()
        source = generation.get_generation(self.project, self.generation)
        scenario = next(iter(delivery.verification_plan.scenarios(source['document'])))
        observation = delivery.PreviewObservation(preview_id=preview['id'], result='failed', note=' 관측 기록 ')
        self.denied(lambda: delivery.save_observation(self.project, self.generation, scenario, observation))
        delivery.worker('observed', preview['id'], token)
        with self.assertRaises(HTTPException) as invalid:
            delivery.save_observation(self.project, self.generation, 'unknown', observation)
        self.assertEqual(invalid.exception.status_code, 404)
        self.denied(lambda: delivery.save_observation(self.project, self.generation, scenario,
                    observation.model_copy(update={'preview_id': uuid4()})))
        saved = delivery.save_observation(self.project, self.generation, scenario, observation)
        self.assertEqual(saved['generation_id'], self.generation)
        self.assertEqual(saved['note'], '관측 기록')
        wiring.initialize(connect)
        state = delivery.review(self.project, self.generation)
        self.assertEqual(state['observations'], [saved])
        self.assertFalse(state['approved'])
        self.assertFalse(state['can_download'])
        self.denied(lambda: delivery.approve(self.project, self.generation, self.approval(preview)))
        cleared = delivery.save_observation(self.project, self.generation, scenario,
                                           observation.model_copy(update={'result': 'unchecked'}))
        self.assertEqual(cleared['note'], '')

    def test_feedback_requires_open_current_preview_and_is_idempotent(self):
        preview, token = self.preview()
        data = self.feedback(preview)
        self.denied(lambda: delivery.submit_feedback(self.project, self.generation, data))
        delivery.worker('observed', preview['id'], token)
        saved = delivery.submit_feedback(self.project, self.generation, data)
        self.assertEqual(saved, delivery.submit_feedback(self.project, self.generation, data))
        self.denied(lambda: delivery.submit_feedback(self.project, self.generation, self.feedback(preview, note='다른 내용')))
        source = generation.get_generation(self.project, self.generation)
        self.assertEqual(saved['files_sha256'], source['files_sha256'])
        self.assertEqual(saved['document_id'], self.fixture.document['id'])
        self.assertEqual(delivery.review(self.project, self.generation)['feedback'][0]['verification_status'], 'queued')

    def test_explicit_requirement_change_never_enqueues_repair_and_survives_restart(self):
        preview, token = self.preview()
        delivery.worker('observed', preview['id'], token)
        data = self.feedback(preview, kind='requirements_change', note='제목 길이 제한을 변경하고 싶습니다.')
        delivery.submit_feedback(self.project, self.generation, data)
        wiring.initialize(connect)
        row = delivery.review(self.project, self.generation)['feedback'][0]
        self.assertEqual(row['kind'], 'requirements_change')
        self.assertIsNone(row['verification_id'])
        with self.assertRaises(ValueError):
            verification.claim(row['id'])

    def test_model_routes_scope_change_or_unknown_observation_to_hold(self):
        preview, token = self.preview()
        delivery.worker('observed', preview['id'], token)
        for decision, step, expected in [('requirements_change', 0, 'preview_requirements_change'),
                                         ('reproduce', 999, 'preview_unmapped')]:
            self.fixture.session_id = uuid4()
            delivery.submit_feedback(self.project, self.generation, self.feedback(preview))
            with patch.object(code_model, 'request_json',
                              return_value={'decision': decision, 'scenario_id': 'REQ-001:2', 'step': step}):
                _, manifest = self.fixture.prepare()
            self.assertEqual(manifest, {'status': 'held'})
            self.assertEqual(delivery.review(self.project, self.generation)['feedback'][0]['error'], expected)

    def test_no_repair_for_pass_unrelated_failure_or_failed_connection(self):
        preview, token = self.preview()
        delivery.worker('observed', preview['id'], token)
        for issue in ('pass', 'unrelated_http_failure', 'connection_failed'):
            self.fixture.session_id = uuid4()
            delivery.submit_feedback(self.project, self.generation, self.feedback(preview))
            with patch.object(code_model, 'request_json',
                              return_value={'decision': 'reproduce', 'scenario_id': 'REQ-001:2', 'step': 1}):
                owner, manifest = self.fixture.prepare()
            evidence = self.fixture.evidence(owner, manifest)
            cases = evidence['observations']['cases']
            if issue == 'unrelated_http_failure':
                cases[2]['responses'][0]['status'] = 200
            if issue == 'connection_failed':
                cases[1]['responses'][0].update(status=0, error='connection refused')
            self.assertEqual(verification.finish(self.fixture.session_id, owner, evidence)['status'], 'held')
            detail = verification.detail(self.project, self.generation, self.fixture.session_id)
            self.assertEqual(detail['error'], 'preview_not_reproduced')
            self.assertEqual(detail['repairs'], [])
            with interview.connection() as db:
                self.assertIsNone(db.execute('SELECT 1 FROM verification_issue').fetchone())

    def test_missing_failed_unobserved_and_partial_confirmation_are_rejected(self):
        self.denied(lambda:delivery.bundle(self.project,self.generation))
        self.fixture.reserve()
        token,manifest=self.fixture.prepare()
        verification.finish(self.fixture.session_id,token,self.fixture.evidence(token,manifest,True))
        self.denied(lambda:delivery.bundle(self.project,self.generation))
        with interview.connection() as db:
            db.execute("UPDATE verification_session SET status='held' WHERE id=%s",(self.fixture.session_id,))
        self.fixture.session_id=uuid4()
        self.verified()
        preview,token=self.preview()
        data=self.approval(preview)
        self.denied(lambda:delivery.approve(self.project,self.generation,data))
        delivery.worker('observed',preview['id'],token)
        for changes in ({'confirmed':False},{'observations':data.observations[:-1]},
                        {'verification_id':uuid4()}):
            self.denied(lambda:delivery.approve(self.project,self.generation,data.model_copy(update=changes)))
        wrong=data.model_copy(update={'observations':[data.observations[0]]*len(data.observations)})
        self.denied(lambda:delivery.approve(self.project,self.generation,wrong))

    def test_bundle_contains_exact_files_evidence_and_human_confirmation_after_restart(self):
        self.verified()
        preview,token=self.preview()
        delivery.worker('observed',preview['id'],token)
        data=self.approval(preview)
        saved=delivery.approve(self.project,self.generation,data)
        self.assertEqual(saved,delivery.approve(self.project,self.generation,data))
        with patch.dict(delivery.os.environ, {"QA_NEXT_ACTIVE": "1"}):
            from dev_agent.engines.qa.next import routes
            routes.initialize()
            old = verification.detail(self.project, self.generation, self.fixture.session_id)
            self.assertEqual(old["legacy_approvals"][0]["id"], saved["id"])
            self.assertFalse(old["current"])
            self.assertFalse(old["requirements_fulfilled"])
            self.denied(lambda: delivery.bundle(self.project, self.generation))
        wiring.initialize(connect)
        self.assertTrue(delivery.review(self.project,self.generation)['approved'])
        self.assertTrue(verification.detail(self.project,self.generation,self.fixture.session_id)['requirements_fulfilled'])
        result=delivery.bundle(self.project,self.generation)
        with zipfile.ZipFile(io.BytesIO(result.body)) as archive:
            expected=generation.get_generation(self.project,self.generation)
            for name,text in expected['files'].items():
                self.assertEqual(archive.read('app/'+name).decode(),text)
            evidence=json.loads(archive.read('verification.json'))
            self.assertEqual(evidence['status'],'passed')
            self.assertNotIn('token',evidence)
            manifest=json.loads(archive.read('manifest.json'))
            self.assertEqual(manifest['files_sha256'],expected['files_sha256'])
            self.assertEqual(json.loads(archive.read('approval.json'))['id'],str(saved['id']))
            self.assertIn('START-HERE.txt',archive.namelist())
        delivery.stop_preview(self.project,self.generation,preview['id'])
        self.assertIsNone(delivery.worker('heartbeat',preview['id'],token))
        self.assertTrue(delivery.review(self.project,self.generation)['can_download'])

    def test_code_approval_plan_and_file_changes_invalidate_old_confirmation(self):
        self.verified()
        preview,token=self.preview()
        delivery.worker('observed',preview['id'],token)
        delivery.approve(self.project,self.generation,self.approval(preview))
        with interview.connection() as db:
            db.execute("UPDATE verification_session SET plan_sha256='different' WHERE id=%s",(self.fixture.session_id,))
        self.denied(lambda:delivery.bundle(self.project,self.generation))
        with interview.connection() as db:
            db.execute('DELETE FROM requirement_approval WHERE document_id=%s',(self.fixture.document['id'],))
        self.denied(lambda:delivery.bundle(self.project,self.generation))
        self.assertIsNone(delivery.worker('heartbeat',preview['id'],token))

    def test_preview_project_boundary_timeout_and_wrong_worker_token(self):
        preview,token=self.preview()
        self.assertIsNone(delivery.worker('observed',preview['id'],uuid4()))
        self.assertIsNone(delivery.worker('heartbeat',preview['id'],uuid4(),{'observed_requests':3}))
        self.assertEqual(delivery.review(self.project,self.generation)['previews'][0]['requests'],0)
        delivery.worker('heartbeat',preview['id'],token,{'observed_requests':3})
        delivery.worker('heartbeat',preview['id'],token)
        self.assertEqual(delivery.review(self.project,self.generation)['previews'][0]['requests'],3)
        with self.assertRaises(HTTPException) as caught:
            delivery.stop_preview(self.fixture.other,self.generation,preview['id'])
        self.assertEqual(caught.exception.status_code,404)
        with interview.connection() as db:
            db.execute("UPDATE app_preview SET heartbeat=now()-interval '1 minute' WHERE id=%s",(preview['id'],))
        self.assertEqual(delivery.review(self.project,self.generation)['previews'][0]['status'],'failed')
        self.assertIsNone(delivery.worker('ready',preview['id'],token,{'port':18089}))

    def test_assets_are_in_zip_and_changes_invalidate_verification_and_confirmation(self):
        import hashlib
        from psycopg.types.json import Jsonb
        source=generation.get_generation(self.project,self.generation)
        files={**source['files'],'static/index.html':'<h1>Asset</h1>','static/main.css':'body{color:green}'}
        hashes=lambda:{name:hashlib.sha256(value.encode()).hexdigest() for name,value in files.items()}
        with interview.connection() as db:
            db.execute('UPDATE code_generation SET files=%s,files_sha256=%s WHERE id=%s',
                       (Jsonb(files),Jsonb(hashes()),self.generation))
        self.verified()
        preview,token=self.preview()
        delivery.worker('observed',preview['id'],token)
        delivery.approve(self.project,self.generation,self.approval(preview))
        with zipfile.ZipFile(io.BytesIO(delivery.bundle(self.project,self.generation).body)) as archive:
            self.assertEqual(archive.read('app/static/main.css').decode(),files['static/main.css'])
            self.assertEqual(json.loads(archive.read('manifest.json'))['files_sha256'],hashes())
        files['static/main.css']='body{color:red}'
        with interview.connection() as db:
            db.execute('UPDATE code_generation SET files=%s WHERE id=%s',(Jsonb(files),self.generation))
        self.denied(lambda:delivery.bundle(self.project,self.generation))
        with interview.connection() as db:
            db.execute('UPDATE code_generation SET files_sha256=%s WHERE id=%s',(Jsonb(hashes()),self.generation))
        self.denied(lambda:delivery.bundle(self.project,self.generation))
