"""Real DB protects UI criteria, observations, versions and the existing repair budget."""
import copy
import json
import unittest
from unittest.mock import patch
from uuid import UUID,uuid4
from fastapi import BackgroundTasks
from psycopg.types.json import Jsonb

from dev_agent.engines.development.generation import code_model
from dev_agent.engines.qa.delivery import service as delivery
from dev_agent.engines.development.execution import execution_feedback
from dev_agent.engines.development.generation import service as generation
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.platform.models import model
from dev_agent.engines.requirements.specification import service as requirements
from dev_agent.engines.qa.verification import service as verification
from dev_agent.main import connect
from tests.fixtures.browser_fixture import PLAN,IMPLEMENTATION,content,files,model_proposal,review
from tests.unit.qa.test_browser import observations


def seed(broken=True, title='Synthetic UI verifier state', *, missing_script=False):
    project=interview.create_project(interview.ProjectInput(request_id=uuid4(),title=title))['id']
    with patch.object(model,'generate',return_value='Synthetic approval interview'):
        interview.send_turn(project,interview.TurnInput(request_id=uuid4(),content='UI fixture requirements'))
    with patch.object(model,'generate',return_value=json.dumps(content())):
        doc=requirements.generate_draft(project,requirements.GenerateInput(request_id=uuid4()))
    requirements.approve_draft(project,doc['id'],requirements.ApprovalInput(version=1,confirmed=True))
    identifier=uuid4()
    generation.start(project,generation.GenerateInput(request_id=identifier,document_id=doc['id'],version=1),BackgroundTasks())
    assets = files(broken)
    if missing_script:
        del assets['static/js/main.js']
    with patch.object(code_model,'generate_artifact',return_value=(assets,IMPLEMENTATION)):
        generation.generate_in_background(identifier)
    return project,identifier,doc


class BrowserStateTests(unittest.TestCase):
    def test_accessible_name_mismatch_reaches_repair_with_approved_and_observed_names(self):
        plan = copy.deepcopy(PLAN)
        plan['schema_version'] = 6
        plan['cases'][0]['steps'][1] = {
            'op':'expect', 'target':{'by':'role','value':'spinbutton'},
            'property':'accessible_name', 'value':'Amount',
        }
        claim = verification.claim(self.session)
        token = UUID(claim['token'])
        with patch.object(verification.verification_model, 'generate', return_value=plan):
            manifest = verification.prepare(self.session, token)
        proof = self.evidence(manifest)
        proof['observations'] = observations(plan)
        responses = proof['observations']['cases'][0]['responses']
        responses[1].update(actual='Amount:', error='Observation timeout: accessible_name')
        responses[2].update(count=0, box=None, error='Approved input name did not resolve')
        self.assertEqual(verification.finish(self.session, token, proof)['status'], 'repair_queued')
        repair_token = UUID(verification.claim(self.session)['token'])
        with patch.object(code_model, 'repair_artifact', return_value=(files(), IMPLEMENTATION)) as repair:
            verification.repair(self.session, repair_token)
        defect, = repair.call_args.args[3]
        self.assertEqual([(row['check']['value'], row['actual']) for row in defect['actual']],
                         [('Amount', 'Amount:')])
        _, new_manifest = self.prepare()
        self.assertEqual(new_manifest['plan_sha256'], manifest['plan_sha256'])

    def test_preview_report_holds_when_reported_property_cannot_be_read(self):
        verification.cancel(self.project, self.generation, self.session)
        preview = delivery.reserve_preview(self.project, self.generation, delivery.Request(request_id=uuid4()))
        claim = delivery.worker('claim', preview['id'])
        owner = UUID(claim['preview']['token'])
        delivery.worker('ready', preview['id'], owner, {'port': 18089})
        delivery.worker('observed', preview['id'], owner)
        self.session = uuid4()
        delivery.submit_feedback(self.project, self.generation, delivery.Feedback(
            request_id=self.session, preview_id=preview['id'], kind='defect', note='초기 입력값이 다릅니다.'))
        with patch.object(code_model, 'request_json',
                          return_value={'decision': 'reproduce', 'scenario_id': 'REQ-001:1', 'step': 2}):
            token, manifest = self.prepare()
        proof = self.evidence(manifest)
        proof['observations']['cases'][0]['responses'][1].update(actual=None, error='Node is not an input element')
        outcome = verification.finish(self.session, token, proof)
        self.assertEqual(outcome['status'], 'held')
        self.assertEqual(outcome['results'][0]['incomplete_steps'], [2])
        self.assertNotIn('defect', outcome['results'][0])
        record = delivery.review(self.project, self.generation)['feedback'][0]
        self.assertEqual(record['error'], 'preview_observation_incomplete')
        self.assertIsNone(record['fixed_generation_id'])
        with interview.connection() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM verification_issue').fetchone())

    def test_unresolved_browser_target_is_held_without_repairing_a_possibly_correct_app(self):
        token,manifest=self.prepare()
        proof=self.evidence(manifest)
        proof['observations']['cases'][0]['responses'][0].update(actual=None,count=0,box=None,error='Expected target was not found')
        outcome=verification.finish(self.session,token,proof)
        self.assertEqual(outcome['status'],'held')
        detail=verification.detail(self.project,self.generation,self.session)
        self.assertEqual(detail['error'],'observation_incomplete')
        self.assertFalse(detail['attempts'][0]['results'][0]['passed'])
        self.assertFalse(detail['repairs'])
        with interview.connection() as db:
            self.assertEqual(db.execute('SELECT count(*) AS n FROM verification_issue').fetchone()['n'],0)
        with self.assertRaises(ValueError):verification.claim(self.session)

    def test_unreadable_property_on_a_unique_target_is_not_an_app_defect(self):
        token,manifest=self.prepare()
        proof=self.evidence(manifest)
        proof['observations']['cases'][0]['responses'][1].update(actual=None,error='Node is not an input element')
        outcome=verification.finish(self.session,token,proof)
        self.assertEqual(outcome['status'],'held')
        self.assertNotIn('defect',outcome['results'][0])
        self.assertEqual(outcome['results'][0]['incomplete_steps'],[2])
        with interview.connection() as db:
            self.assertEqual(db.execute('SELECT count(*) AS n FROM verification_issue').fetchone()['n'],0)

    def test_execution_defect_does_not_turn_incomplete_browser_observations_into_repair_input(self):
        token,manifest=self.prepare()
        run=execution_feedback.begin(self.session,token)
        proof=self.evidence(manifest)
        proof['observations']['cases'][0]['responses'][0].update(actual=None,count=0,box=None,error='Target not found')
        outcome=execution_feedback.finish(self.session,token,{'run_id':run['execution']['id'],'stage':'tests','exit_code':1,
            'log':'Actual generated test failed','observations':proof})
        self.assertEqual(outcome['status'],'held')
        detail=verification.detail(self.project,self.generation,self.session)
        self.assertEqual(detail['error'],'observation_incomplete')
        self.assertNotIn('defect',detail['attempts'][0]['results'][0])
        self.assertFalse(detail['repairs'])
        with interview.connection() as db:
            issues=db.execute('SELECT scenario_id,attempts FROM verification_issue').fetchall()
        self.assertEqual(issues,[{'scenario_id':'execution','attempts':0}])

    def test_failed_action_does_not_attribute_later_values_to_the_requested_operation(self):
        token,manifest=self.prepare()
        proof=self.evidence(manifest)
        proof['observations']['cases'][0]['responses'][2].update(error='Input is not editable')
        proof['observations']['cases'][0]['responses'][4].update(actual='0', error='Observation timeout: text')
        proof['observations']['cases'][0]['console_errors']=['Synthetic console error after incomplete input']
        outcome=verification.finish(self.session,token,proof)
        self.assertEqual(outcome['status'],'held')
        self.assertNotIn('defect',outcome['results'][0])
        self.assertEqual(outcome['results'][0]['incomplete_steps'],list(range(3,11)))
        self.assertEqual(outcome['results'][0]['mismatch_steps'],[])

    def test_incomplete_recheck_preserves_prior_issue_report_and_repair_count(self):
        token,manifest=self.prepare()
        from psycopg.types.json import Jsonb
        previous={'generation_id':'previous-code','actual':'Prior independently observed mismatch'}
        with interview.connection() as db:
            db.execute('INSERT INTO verification_issue(document_id,scenario_id,attempts,report) VALUES (%s,%s,2,%s)',
                (self.document['id'],'REQ-001:1',Jsonb(previous)))
        proof=self.evidence(manifest)
        proof['observations']['cases'][0]['responses'][1].update(actual=None,error='Cannot read input value')
        self.assertEqual(verification.finish(self.session,token,proof)['status'],'held')
        with interview.connection() as db:
            issue=db.execute('SELECT attempts,report,resolved FROM verification_issue').fetchone()
        self.assertEqual(issue,{'attempts':2,'report':previous,'resolved':False})

    def test_confirmed_mismatch_reaches_repair_before_a_later_failed_action(self):
        from psycopg.types.json import Jsonb
        token, manifest = self.prepare()
        with interview.connection() as db:
            db.execute('INSERT INTO verification_issue(document_id,scenario_id,attempts,report) VALUES (%s,%s,2,%s)',
                       (self.document['id'], 'REQ-001:2', Jsonb({'generation_id': str(self.generation)})))
        proof = self.evidence(manifest, fail=True)
        proof['observations']['cases'][0]['responses'][5].update(error='Action target missing')
        proof['observations']['cases'][1]['responses'][0].update(actual=None, count=0, box=None, error='Target missing')
        outcome = verification.finish(self.session, token, proof)
        self.assertEqual(outcome['status'], 'repair_queued')
        first, second = outcome['results'][:2]
        self.assertEqual(first['mismatch_steps'], [5])
        self.assertEqual(first['incomplete_steps'], list(range(6, 11)))
        self.assertEqual(first['defect']['reproduction'], PLAN['cases'][0]['steps'][:5])
        self.assertEqual([item['step'] for item in first['defect']['actual']], [5])
        self.assertNotIn('defect', second)
        self.assertEqual(second['mismatch_steps'], [])

        repair_token = UUID(verification.claim(self.session)['token'])
        with patch.object(code_model, 'repair_artifact', return_value=(files(), IMPLEMENTATION)) as repair:
            verification.repair(self.session, repair_token)
        self.assertEqual(repair.call_args.args[3], [first['defect']])
        token, candidate = self.prepare()
        self.assertEqual(candidate['plan_sha256'], manifest['plan_sha256'])
        proof = self.evidence(candidate)
        proof['observations']['cases'][0]['responses'][5].update(error='Action target missing')
        outcome = verification.finish(self.session, token, proof)
        self.assertEqual(outcome['status'], 'held')
        self.assertEqual(outcome['results'][0]['mismatch_steps'], [])
        self.assertTrue(outcome['results'][0]['incomplete_steps'])
        self.assertNotIn('defect', outcome['results'][0])
        detail = verification.detail(self.project, self.generation, self.session)
        self.assertEqual(detail['error'], 'observation_incomplete')
        self.assertEqual(detail['repairs'][0]['issue_counts'], {'REQ-001:1': 1})

    def test_held_verification_releases_only_its_own_interrupted_execution(self):
        token,manifest=self.prepare()
        run=execution_feedback.begin(self.session,token)
        verification.hold(self.session,token,'observer infrastructure failed')
        unrelated=uuid4()
        with interview.connection() as db:
            db.execute("INSERT INTO execution_run(id,generation_id,status,token) VALUES (%s,%s,'running',%s)",
                       (unrelated,self.generation,uuid4()))
            verification.recover(db)
        with interview.connection() as db:
            rows={str(r['id']):r for r in db.execute('SELECT id,status,error FROM execution_run')}
        self.assertEqual(rows[run['execution']['id']]['status'],'failed')
        self.assertEqual(rows[run['execution']['id']]['error'],'verification_interrupted')
        self.assertEqual(rows[str(unrelated)]['status'],'running')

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

    def test_claimed_interface_is_hash_bound_before_model_and_saved_in_trace(self):
        token=UUID(verification.claim(self.session)['token'])
        source=verification.interface_source(self.session,token)
        snapshot={'schema_version':1,'generation_id':str(source['id']),'files_sha256':source['files_sha256'],
                  'controls':[],'named_regions':[],'errors':['app_not_running'],'truncated':False}
        with patch.object(verification.verification_model,'generate',return_value=copy.deepcopy(PLAN)) as client:
            wrong={**snapshot,'files_sha256':{}}
            with self.assertRaises(ValueError):verification.prepare(self.session,token,wrong)
            client.assert_not_called()
            verification.prepare(self.session,token,snapshot)
        self.assertTrue(client.call_args.kwargs['ui_interface']['discovery_errors_present'])
        self.assertNotIn('errors',client.call_args.kwargs['ui_interface'])
        trace=verification.detail(self.project,self.generation,self.session)['attempts'][0]['planning_trace']
        self.assertEqual(trace,[{'stage':'interface','payload':snapshot}])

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

    def test_public_data_request_mismatch_reaches_repair_and_keeps_transport(self):
        transport={'method':'GET','path':'/public/tides','query':{'port':'name'},'requirement_ids':['REQ-001']}
        context={'public_data_transport':transport}
        with connect() as db:
            db.execute('UPDATE code_generation SET official_api_context=%s WHERE id=%s',(Jsonb(context),self.generation))
        plan=copy.deepcopy(PLAN)
        steps=plan['cases'][0]['steps']
        steps.extend([{'op':'public_data_fixture','fixture':1,'query':{'port':'west'},
                       'status':200,'body':'{}','hold':False},steps[3],
                      {'op':'public_data_observe','fixture':1},steps[-1]])
        token=UUID(verification.claim(self.session)['token'])
        with patch.object(verification.verification_model,'generate',return_value=plan) as planner:
            manifest=verification.prepare(self.session,token)
        self.assertEqual(planner.call_args.kwargs['public_data'],transport)
        evidence=self.evidence(manifest)
        evidence['observations']=observations(plan)
        setup,_,observed,_=evidence['observations']['cases'][0]['responses'][-4:]
        setup.update(count=None,box=None)
        observed.update(count=None,box=None,actual={'matched':False,'requests':['http://127.0.0.1:8080/public/tide']})
        outcome=verification.finish(self.session,token,evidence)
        self.assertEqual(outcome['status'],'repair_queued')
        self.assertEqual(outcome['results'][0]['defect']['public_data_transport'],transport)
        repair_token=UUID(verification.claim(self.session)['token'])
        with patch.object(code_model,'repair_artifact',return_value=(files(),IMPLEMENTATION)):
            verification.repair(self.session,repair_token)
        _,new=self.prepare()
        self.assertEqual(new['plan_sha256'],manifest['plan_sha256'])
        self.assertEqual(new['generation']['official_api_context'],context)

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

    def test_exhausted_execution_issue_leaves_browser_issue_eligible(self):
        token, manifest = self.prepare()
        # Seed prior attempts for the same approval using a genuine earlier browser observation.
        verification.finish(self.session, token, self.evidence(manifest, True))
        verification.cancel(self.project, self.generation, self.session)
        self.session = uuid4()
        verification.reserve(self.project, self.generation, verification.ReserveInput(request_id=self.session))
        token, manifest = self.prepare()
        with interview.connection() as db:
            db.execute("UPDATE verification_issue SET attempts=1 WHERE scenario_id='REQ-001:1'")
            db.execute("""INSERT INTO verification_issue(document_id,scenario_id,attempts,report)
                SELECT document_id,'execution',3,'{}'::jsonb FROM code_generation WHERE id=%s""",
                (self.generation,))

        def fail_execution(token, manifest, browser_failed):
            run = execution_feedback.begin(self.session, token)
            return execution_feedback.finish(self.session, token, {
                'run_id': run['execution']['id'], 'stage': 'tests', 'exit_code': 1,
                'log': 'Generated test assertion failed', 'observations': self.evidence(manifest, browser_failed),
            })

        self.assertEqual(fail_execution(token, manifest, True)['status'], 'repair_queued')
        repair_token = UUID(verification.claim(self.session)['token'])
        with patch.object(code_model, 'repair_artifact', return_value=(files(), IMPLEMENTATION)) as repair:
            verification.repair(self.session, repair_token)
        self.assertEqual([defect['scenario_id'] for defect in repair.call_args.args[3]], ['REQ-001:1'])

        token, repaired = self.prepare()
        self.assertEqual(repaired['plan_sha256'], manifest['plan_sha256'])
        self.assertEqual(fail_execution(token, repaired, False)['status'], 'held')
        detail = verification.detail(self.project, self.generation, self.session)
        self.assertEqual(detail['error'], 'repair_limit')
        self.assertEqual([r['issue_counts'] for r in detail['repairs']], [{'REQ-001:1': 2}])
        self.assertEqual(detail['attempts'][-1]['results'][-1]['defect']['scenario_id'], 'execution')
        with interview.connection() as db:
            issues = db.execute('SELECT scenario_id,attempts,resolved FROM verification_issue').fetchall()
        self.assertCountEqual(issues, [
            {'scenario_id': 'REQ-001:1', 'attempts': 2, 'resolved': True},
            {'scenario_id': 'execution', 'attempts': 3, 'resolved': False},
        ])
        with self.assertRaises(ValueError):
            verification.claim(self.session)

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
            self.assertEqual(evidence['plan']['schema_version'],6)
            self.assertTrue(evidence['attempts'][0]['results'][0]['screenshot']['sha256'])
        delivery.stop_preview(self.project,self.generation,preview['id'])

    def test_model_plan_and_review_trace_survive_a_held_proposal(self):
        token=UUID(verification.claim(self.session)['token'])
        answers=[model_proposal(PLAN['cases'][0]),review(PLAN['cases'][0],'missing','Missing approved post-action outcome')]*2
        with patch.object(code_model,'request_json',side_effect=answers):
            with self.assertRaises(model.ModelError):verification.prepare(self.session,token)
        verification.hold(self.session,token,'invalid plan')
        detail=verification.detail(self.project,self.generation,self.session)
        self.assertEqual(detail['status'],'held')
        self.assertIsNone(detail['plan'])
        trace=detail['attempts'][0]['planning_trace']
        self.assertEqual([e['stage'] for e in trace],['proposal','review','proposal','review'])
        self.assertEqual(trace[-1]['payload']['procedures'][0]['reason'],'Missing approved post-action outcome')
        self.assertFalse(detail['repairs'])
        self.assertNotIn(str(token),json.dumps(trace))

    def test_accepted_model_plan_keeps_proposal_review_audit_without_code_context(self):
        token=UUID(verification.claim(self.session)['token'])
        answers=[]
        for case in PLAN['cases']:answers += [model_proposal(case),review(case)]
        with patch.object(code_model,'request_json',side_effect=answers):manifest=verification.prepare(self.session,token)
        self.assertEqual(manifest['plan'],PLAN)
        trace=verification.detail(self.project,self.generation,self.session)['attempts'][0]['planning_trace']
        self.assertEqual(len(trace),6)
        self.assertTrue(all(e['elapsed_seconds']>=0 for e in trace))
        self.assertFalse(any('files' in e['payload'] for e in trace))


if __name__=='__main__':unittest.main()
