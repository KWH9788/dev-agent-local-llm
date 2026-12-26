"""Coverage content review and trusted execution failures, independent of GPU loading."""
import copy
import json
import unittest
from unittest.mock import patch
from uuid import UUID,uuid4

from dev_agent.engines.development.generation import code_model
from dev_agent.engines.development.execution import service as execution
from dev_agent.engines.development.execution import execution_feedback
from dev_agent.engines.requirements.conversation import service as interview
from dev_agent.platform.models import model
from dev_agent.engines.qa.verification import service as verification
from dev_agent.engines.qa.verification import verification_model
from dev_agent.engines.qa.verification import verification_plan
import tests.unit.qa.test_verification as test_verification
from tests.fixtures.verification_fixture import PLAN, content, FIXED_FILES, IMPLEMENTATION


def covered(case, scenario):
    value=copy.deepcopy(case)
    value['coverage']=[{'source_step':i,'request_indices':[min(i,len(value['steps']))],
                        'rationale':'해당 승인 입력과 기대 응답을 직접 비교'}
                       for i in range(1,len(scenario['steps'])+1)]
    return value


class CoverageTests(unittest.TestCase):
    def test_text_samples_compile_explicit_nested_locations_and_reject_bad_references(self):
        proposal={'steps':[{'body':{'rows':[{'a/b~c':''}],'other':''}}],
                  'text_samples':[{'length':7,'request_index':1,'json_pointer':'/rows/0/a~1b~0c'},
                                  {'length':23,'request_index':1,'json_pointer':'/other'}]}
        compiled=verification_model.place_text_samples(proposal,[7,23])
        concrete=verification_plan.materialize_body(compiled['steps'][0]['body'])
        self.assertEqual(len(concrete['rows'][0]['a/b~c']),7)
        self.assertEqual(len(concrete['other']),23)
        self.assertEqual(proposal['steps'][0]['body']['other'],'')
        for update in ({'request_index':2},{'json_pointer':'/missing'},{'json_pointer':'/rows/0'},
                       {'json_pointer':'/rows/0/a~2b'},{'length':8}):
            bad=copy.deepcopy(proposal);bad['text_samples'][0].update(update)
            with self.assertRaises(ValueError):verification_model.place_text_samples(bad,[7,23])

    def document(self):
        value={'content':content()};value['content']['requirements'][0]['id']='REQ-001'
        return value

    def cases(self,document):
        return [covered(case,scenario) for case,scenario in zip(PLAN['cases'],verification_plan.scenarios(document).values())]

    def test_structural_references_and_legacy_digest(self):
        document=self.document();plan={'schema_version':4,'cases':self.cases(document)}
        verification_plan.validate(plan,document)
        self.assertEqual(verification_plan.validate(PLAN,document),PLAN)
        for change in (lambda c:c['coverage'].pop(),lambda c:c['coverage'].append(c['coverage'][0]),
                       lambda c:c['coverage'][0].update(request_indices=[99]),
                       lambda c:c['coverage'][0].update(request_indices=[1,1]),
                       lambda c:c['coverage'][0].update(rationale=' ')):
            bad=copy.deepcopy(plan);change(bad['cases'][1])
            with self.assertRaises(ValueError):verification_plan.validate(bad,document)

    def test_content_review_rejects_wrong_field_and_repairs_once_without_code_context(self):
        document=self.document();cases=self.cases(document)
        # A valid length in the wrong field passes shape/length checks; content review must reject it.
        wrong=copy.deepcopy(cases[1]);wrong['steps'][1]['body']={'unrelated':{'$sample_text':101}}
        responses=[cases[0],{'issues':[]},wrong,{'issues':['제목 조건을 unrelated 필드로 검사했다']},cases[1],{'issues':[]},cases[2],{'issues':[]}]
        with patch.object(code_model,'request_json',side_effect=responses) as client:
            result=verification_model.generate(document)
        self.assertEqual(result,verification_plan.validate({'schema_version':4,'cases':cases},document))
        self.assertIn('previous_proposal',client.call_args_list[4].args[1])
        for call in client.call_args_list:
            self.assertNotIn('files',call.args[1]);self.assertEqual(call.args[1]['document'],document)
        self.assertNotEqual(client.call_args_list[0].args[0],client.call_args_list[1].args[0])

    def test_repeated_review_omission_and_unsupported_are_held_not_silently_passed(self):
        document=self.document();cases=self.cases(document)
        with patch.object(code_model,'request_json',side_effect=[cases[0],{'issues':['사후 상태 검사 누락']},cases[0],{'issues':['사후 상태 검사 누락']}]) as client:
            with self.assertRaises(model.ModelError):verification_model.generate(document)
        self.assertEqual(client.call_count,4)
        with patch.object(code_model,'request_json',return_value={'error':'외부 서비스 필요'}):
            with self.assertRaises(model.ModelError):verification_model.generate(document)

    def test_other_condition_types_are_reviewed_from_approval_not_built_in_answers(self):
        for steps in (['준비','수량 변경','변경 후 조회'], ['키 없음 거부','잘못된 키 거부']):
            document=self.document(); scenario=document['content']['requirements'][0]['scenarios'][0]
            scenario['steps']=steps
            case=covered(PLAN['cases'][0],scenario)
            with patch.object(code_model,'request_json',return_value={'issues':['승인 절차의 일부 입력이 없음']}) as client:
                self.assertTrue(verification_model.review_case(document,'REQ-001:1',scenario,case)['issues'])
                self.assertEqual(client.call_args.args[1]['scenario']['steps'],steps)


class ExecutionRepairTests(unittest.TestCase):
    def setUp(self):
        self.f=test_verification.VerificationTests('test_model_preparation_failure_holds_queue_without_consuming_attempt');self.f.setUp()

    def tearDown(self):self.f.tearDown()

    def failure(self,stage='tests',code=1):
        row=execution.reserve(self.f.project,self.f.generation,execution.RunInput(request_id=uuid4()))
        claim=execution.claim(row['id'])
        return execution.update(row['id'],UUID(claim['execution']['token']),stage,'ModuleNotFoundError: unsupported dependency',code)

    def test_failed_run_queues_automatic_repair_preserves_log_and_new_code(self):
        run=self.failure()
        history=verification.history(self.f.project,self.f.generation)['verifications']
        self.assertEqual(len(history),1);session=history[0]['id']
        self.assertEqual(history[0]['status'],'repair_queued')
        token=UUID(verification.claim(session)['token'])
        with patch.object(code_model,'repair_artifact',return_value=(FIXED_FILES,IMPLEMENTATION)) as client:
            repaired=verification.repair(session,token)
        defect=client.call_args.args[3][0]
        self.assertEqual(defect['run_id'],str(run['id']));self.assertIn('ModuleNotFoundError',defect['actual'])
        self.assertEqual(verification.history(self.f.project,self.f.generation)['verifications'][0]['current_generation_id'],UUID(repaired['generation_id']))
        self.assertEqual(verification.history(self.f.project,self.f.generation)['verifications'][0]['status'],'queued')

    def test_timeout_interruption_and_stale_code_do_not_trigger_model_repair(self):
        self.failure(code=124)
        self.assertFalse(verification.history(self.f.project,self.f.generation)['verifications'])

    def test_pipeline_execution_failure_keeps_http_defects_and_plan_then_resolves(self):
        self.f.reserve();token,manifest=self.f.prepare()
        artifact=execution_feedback.begin(self.f.session_id,token)
        evidence={'run_id':artifact['execution']['id'],'stage':'tests','exit_code':1,'log':'AssertionError in generated tests',
                  'observations':self.f.evidence(token,manifest,True)}
        self.assertEqual(execution_feedback.finish(self.f.session_id,token,evidence)['status'],'repair_queued')
        detail=verification.detail(self.f.project,self.f.generation,self.f.session_id)
        self.assertEqual({r['id'] for r in detail['attempts'][0]['results'] if not r['passed']},{'REQ-001:2','execution'})
        with interview.connection() as db:
            row=db.execute("SELECT attempts,report FROM verification_issue WHERE document_id=%s AND scenario_id='execution'",(self.f.document['id'],)).fetchone()
        self.assertEqual(row['attempts'],0);self.assertIn('AssertionError',row['report']['actual'])
        repairtoken=UUID(verification.claim(self.f.session_id)['token'])
        with patch.object(code_model,'repair_artifact',return_value=(FIXED_FILES,IMPLEMENTATION)):verification.repair(self.f.session_id,repairtoken)
        token2,manifest2=self.f.prepare();artifact2=execution_feedback.begin(self.f.session_id,token2)
        execution_feedback.finish(self.f.session_id,token2,{'run_id':artifact2['execution']['id'],'stage':'tests','exit_code':0,'log':'PASS'})
        self.assertEqual(verification.finish(self.f.session_id,token2,self.f.evidence(token2,manifest2))['status'],'passed')
        self.assertEqual(manifest2['plan_sha256'],manifest['plan_sha256'])

    def test_fixed_execution_key_survives_stage_changes_and_three_repairs(self):
        self.failure('build')
        session=verification.history(self.f.project,self.f.generation)['verifications'][0]['id']
        for count in range(1,4):
            token=UUID(verification.claim(session)['token'])
            changed={**FIXED_FILES,'README.md':f'repair {count}'}
            with patch.object(code_model,'repair_artifact',return_value=(changed,IMPLEMENTATION)):verification.repair(session,token)
            token2=UUID(verification.claim(session)['token'])
            with patch.object(verification_model,'generate',return_value=copy.deepcopy(PLAN)):verification.prepare(session,token2)
            artifact=execution_feedback.begin(session,token2)
            result=execution_feedback.finish(session,token2,{'run_id':artifact['execution']['id'], 'stage':('startup' if count==1 else 'tests'),'exit_code':1,'log':f'different error {count}'})
            self.assertEqual(result['status'],'held' if count==3 else 'repair_queued')
        with interview.connection() as db:
            row=db.execute("SELECT attempts FROM verification_issue WHERE document_id=%s AND scenario_id='execution'",(self.f.document['id'],)).fetchone()
        self.assertEqual(row['attempts'],3)
        next_id=uuid4();verification.reserve(self.f.project,UUID(str(artifact['id'])),verification.ReserveInput(request_id=next_id))
        token=UUID(verification.claim(next_id)['token']);artifact=execution_feedback.begin(next_id,token)
        self.assertEqual(execution_feedback.finish(next_id,token,{'run_id':artifact['execution']['id'],'stage':'tests','exit_code':1,'log':'still failing'})['status'],'held')
