"""Real DB protects UI criteria, observations, versions and the existing repair budget."""
import copy
import json
import unittest
from unittest.mock import patch
from uuid import UUID,uuid4
from fastapi import BackgroundTasks

from dev_agent import code_model,delivery,execution_feedback,generation,interview,model,requirements,verification
from dev_agent.main import connect
from browser_fixture import PLAN,IMPLEMENTATION,content,files
from test_browser import observations


def seed(broken=True):
    project=interview.create_project(interview.ProjectInput(request_id=uuid4(),title='Synthetic UI verifier state'))['id']
    with patch.object(model,'generate',return_value='Synthetic approval interview'):
        interview.send_turn(project,interview.TurnInput(request_id=uuid4(),content='UI fixture requirements'))
    with patch.object(model,'generate',return_value=json.dumps(content())):
        doc=requirements.generate_draft(project,requirements.GenerateInput(request_id=uuid4()))
    requirements.approve_draft(project,doc['id'],requirements.ApprovalInput(version=1,confirmed=True))
    identifier=uuid4()
    generation.start(project,generation.GenerateInput(request_id=identifier,document_id=doc['id'],version=1),BackgroundTasks())
    with patch.object(code_model,'generate_artifact',return_value=(files(broken),IMPLEMENTATION)):
        generation.generate_in_background(identifier)
    return project,identifier,doc


class BrowserStateTests(unittest.TestCase):
    def setUp(self):
        interview.initialize(connect)
        with connect() as db:db.execute('TRUNCATE execution_run,generated_check,code_generation,requirement_approval,requirement_draft,interview_turn,interview_project RESTART IDENTITY CASCADE')
        self.project,self.generation,self.document=seed()
        self.session=uuid4()
        verification.reserve(self.project,self.generation,verification.ReserveInput(request_id=self.session))

    def tearDown(self):
        with interview.connection() as db:
            db.execute("UPDATE verification_session SET status='held',error='test_cleanup' WHERE status=ANY(%s)",(list(verification.ACTIVE),))
            verification.recover(db)

    def prepare(self):
        token=UUID(verification.claim(self.session)['token'])
        with patch.object(verification.verification_model,'generate',return_value=copy.deepcopy(PLAN)):
            manifest=verification.prepare(self.session,token)
        return token,manifest

    def evidence(self,manifest,fail=False):
        actual=observations()
        if fail:actual['cases'][0]['responses'][4]['actual']='0'
        return {'attempt_id':manifest['attempt_id'],'generation_id':str(manifest['generation']['id']),
            'files_sha256':manifest['generation']['files_sha256'],'plan_sha256':manifest['plan_sha256'],
            'exit_code':0,'log':'Synthetic UI state transition evidence; actual interpreter tested separately','observations':actual}

    def test_ui_defect_repair_reuses_exact_plan_and_exposes_observed_screen(self):
        token,manifest=self.prepare()
        outcome=verification.finish(self.session,token,self.evidence(manifest,True))
        self.assertEqual(outcome['status'],'repair_queued')
        report=outcome['results'][0]['defect']
        self.assertEqual(report['reproduction'],PLAN['cases'][0]['steps'])
        self.assertEqual(report['actual'][4]['actual'],'0')
        self.assertTrue(report['screenshot_sha256'])
        repair_token=UUID(verification.claim(self.session)['token'])
        with patch.object(code_model,'repair_artifact',return_value=(files(),IMPLEMENTATION)):
            verification.repair(self.session,repair_token)
        token,new=self.prepare()
        self.assertEqual(new['plan_sha256'],manifest['plan_sha256'])
        self.assertNotEqual(new['generation']['id'],manifest['generation']['id'])
        executed=execution_feedback.begin(self.session,token)
        execution_feedback.finish(self.session,token,{'run_id':executed['execution']['id'],'stage':'tests','exit_code':0,
                                                     'log':'Synthetic repaired-code execution evidence'})
        self.assertEqual(verification.finish(self.session,token,self.evidence(new))['status'],'passed')
        self.assertEqual(delivery.review(self.project,new['generation']['id'])['blockers'],[])
        detail=verification.detail(self.project,self.generation,self.session)
        self.assertFalse(detail['requirements_fulfilled'])
        self.assertTrue(detail['attempts'][1]['results'][0]['screenshot']['png_base64'])
        self.assertEqual(detail['repairs'][0]['issue_counts'],{'REQ-001:1':1})
        self.assertNotIn(str(token),json.dumps(detail,default=str))

    def test_ui_third_failure_stays_held_across_new_session(self):
        for attempt in range(4):
            token,manifest=self.prepare()
            outcome=verification.finish(self.session,token,self.evidence(manifest,True))
            if attempt==3:
                self.assertEqual(outcome['status'],'held');break
            repair_token=UUID(verification.claim(self.session)['token'])
            candidate=files(True);candidate['static/js/main.js']+=f'\n// Synthetic repair attempt {attempt}\n'
            with patch.object(code_model,'repair_artifact',return_value=(candidate,IMPLEMENTATION)):
                verification.repair(self.session,repair_token)
        with self.assertRaises(ValueError):verification.claim(self.session)
        detail=verification.detail(self.project,self.generation,self.session)
        self.session=uuid4()
        verification.reserve(self.project,detail['current_generation_id'],verification.ReserveInput(request_id=self.session))
        token,manifest=self.prepare()
        self.assertEqual(verification.finish(self.session,token,self.evidence(manifest,True))['status'],'held')
        with self.assertRaises(ValueError):verification.claim(self.session)

    def test_generated_test_failure_and_browser_failure_share_original_attempt(self):
        token,manifest=self.prepare()
        source=execution_feedback.begin(self.session,token)
        result=execution_feedback.finish(self.session,token,{'run_id':source['execution']['id'],'stage':'tests','exit_code':1,
            'log':'Actual generated test assertion failed','observations':self.evidence(manifest,True)})
        self.assertEqual(result['status'],'repair_queued')
        detail=verification.detail(self.project,self.generation,self.session)
        self.assertEqual({r['id'] for r in detail['attempts'][0]['results'] if not r['passed']},{'REQ-001:1','execution'})

    def test_wrong_hash_missing_observations_and_interface_replacement_cannot_pass(self):
        token,manifest=self.prepare()
        for field,value in (('plan_sha256','old'),('files_sha256',{}),('observations',{'cases':[]})):
            proof=self.evidence(manifest);proof[field]=value
            with self.assertRaises(ValueError):verification.finish(self.session,token,proof)
        verification.finish(self.session,token,self.evidence(manifest,True))
        token=UUID(verification.claim(self.session)['token'])
        with patch.object(code_model,'repair_artifact',return_value=(files(),{**IMPLEMENTATION,'interface':'browser-ui'})):
            with self.assertRaises(ValueError):verification.repair(self.session,token)

    def test_synthetic_ui_confirmation_requires_observed_preview_and_preserves_screen_evidence(self):
        token,manifest=self.prepare()
        run=execution_feedback.begin(self.session,token)
        execution_feedback.finish(self.session,token,{'run_id':run['execution']['id'],'stage':'tests','exit_code':0,
                                                     'log':'Synthetic successful generated test evidence'})
        verification.finish(self.session,token,self.evidence(manifest))
        self.assertEqual(delivery.review(self.project,self.generation)['blockers'],[])
        preview=delivery.reserve_preview(self.project,self.generation,delivery.Request(request_id=uuid4()))
        claim=delivery.worker('claim',preview['id']);preview_token=UUID(claim['preview']['token'])
        delivery.worker('ready',preview['id'],preview_token,{'port':18129})
        data=delivery.Approval(request_id=uuid4(),preview_id=preview['id'],verification_id=self.session,confirmed=True,
            observations=[delivery.Observation(scenario_id=c['id'],passed=True,note='Synthetic state transition confirmation') for c in PLAN['cases']])
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):delivery.approve(self.project,self.generation,data)
        delivery.worker('observed',preview['id'],preview_token)
        delivery.approve(self.project,self.generation,data)
        import io,zipfile
        with zipfile.ZipFile(io.BytesIO(delivery.bundle(self.project,self.generation).body)) as archive:
            evidence=json.loads(archive.read('verification.json'))
            self.assertEqual(evidence['plan']['schema_version'],5)
            self.assertTrue(evidence['attempts'][0]['results'][0]['screenshot']['sha256'])
        delivery.stop_preview(self.project,self.generation,preview['id'])


if __name__=='__main__':unittest.main()
