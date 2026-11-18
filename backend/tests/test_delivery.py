"""Final confirmation never substitutes for a current independent verification."""
import copy
import io
import json
import unittest
import zipfile
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi import HTTPException
from dev_agent import delivery, execution, generation, interview, verification, verification_model
from dev_agent.main import connect
import test_verification
from verification_fixture import PLAN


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

    def approval(self,preview):
        source=generation.get_generation(self.project,self.generation)
        return delivery.Approval(request_id=uuid4(),preview_id=preview['id'],
            verification_id=self.fixture.session_id,confirmed=True,observations=[
                delivery.Observation(scenario_id=identifier,passed=True,note='실제 조작 결과 일치')
                for identifier in delivery.verification_plan.scenarios(source['document'])])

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
        interview.initialize(connect)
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
