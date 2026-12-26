import base64
import copy
import hashlib
import json
import unittest
from unittest.mock import patch

from dev_agent.engines.qa.verification import browser_interface
from dev_agent.engines.qa.verification import browser_model
from dev_agent.engines.qa.verification import browser_obligations
from dev_agent.engines.qa.verification import browser_plan
from dev_agent.engines.development.generation import code_model
from dev_agent.platform.models import model
from dev_agent.engines.qa.verification import verification_model, verification_plan
from tests.fixtures.browser_fixture import PLAN,IMPLEMENTATION,document,model_proposal,proposal,review
from tests.fixtures import browser_storage_fixture

PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9ZlS8AAAAASUVORK5CYII=')


def observations(plan=PLAN):
    return {'cases':[{'id':case['id'],'responses':[{'op':s['op'],'actual':s['value'] if s['op']=='expect' else None,
        'error':'','count':1,'box':{'x':0,'y':0,'width':100,'height':20}} for s in case['steps']], 'console_errors':[],
        'screenshot':{'png_base64':base64.b64encode(PNG).decode(),'sha256':hashlib.sha256(PNG).hexdigest()}}
        for case in plan['cases']]}


class BrowserPlanTests(unittest.TestCase):
    def test_repair_model_receives_confirmed_observations_instead_of_full_case_results(self):
        case = browser_plan.concrete(PLAN['cases'][0])
        findings = browser_plan.confirmed_mismatches(case,case['steps'],{
            'mismatch_steps':[5], 'incomplete_steps':[],
            'responses':[{'actual':'0','count':1} for step in case['steps']],
        })
        actions = [{'step':4,**case['steps'][3]}]
        defect = {'scenario_id':case['id'],'expected':'The applied value is 2.','test_version':'plan',
                  'reproduction':case['steps'],'actual':[{'actual':'0'}],
                  'confirmed_observations':findings,'reproduction_actions':actions,
                  'verified_checkpoints':[{'step':1,'check':case['steps'][0],'actual':'0'}],
                  'preview_request_id':'preview','preview_observation_step':5}
        focused = code_model.browser_repair_report(defect)
        self.assertEqual(focused['actual'],findings)
        self.assertEqual(focused['reproduction'],actions)
        self.assertEqual(focused['verified_checkpoints'],defect['verified_checkpoints'])
        self.assertEqual(focused['preview_observation_step'],5)
        self.assertEqual(focused['test_version'],'plan')
        self.assertEqual(defect['reproduction'],case['steps'])
        legacy = {'scenario_id':case['id'],'actual':[{'actual':'0'}]}
        self.assertEqual(code_model.browser_repair_report(legacy),legacy)

    def test_repair_checkpoints_are_recent_successes_before_first_failure(self):
        check = {'op':'expect','target':{'by':'text','value':'Panel ready'},'property':'visible','value':True}
        steps = [check]*5+[{'op':'reload'}]+[check]*5
        responses = [{'actual':True,'error':''} for step in steps]
        responses[1] = {'actual':None,'error':'Target unreadable'}
        responses[9] = {'actual':False,'error':'Observation timeout: visible'}
        result = {'responses':responses,'mismatch_steps':[10],'incomplete_steps':[2,8]}
        self.assertEqual(browser_plan.verified_checkpoints(steps,result),
                         [{'step':i,'check':check,'actual':True} for i in (4,5,7,9)])

    def test_editor_readback_uses_committed_value_after_reopening(self):
        description = ('Initially, show "Summary". Click Edit to open the editor. '
                       'The editor prefills the field with the current value. Apply shows Edit again.')
        scenario = {'kind':'normal','steps':['Click Edit','Enter Extended','Click Apply'],
                    'expected':'The updated summary is shown. An Apply button is visible while editing.'}
        edit = {'op':'click','target':browser_obligations.current_button('Edit')}
        save = {'op':'click','target':browser_obligations.current_button('Apply')}
        initial = {'op':'expect','target':{'by':'text','value':'Summary'},'property':'visible','value':True}
        edited = {'op':'expect','target':{'by':'text','value':'Updated summary'},'property':'visible','value':True}
        field = {'by':'input','value':'editable'}
        fill = {'op':'fill','target':field,'value':'Extended'}
        readback = {'op':'expect','target':field,'property':'value','value':'Extended'}
        procedures = [{'steps':[initial,edit,initial]}, {'steps':[fill]}, {'steps':[save,edited]}]
        untouched = copy.deepcopy(procedures)
        buttons = browser_obligations.approved_editor_readback(description,scenario,{1:'Edit'})
        self.assertEqual(buttons,('Edit','Apply'))
        unsupported = description.replace('with the current value','with an empty value')
        browser_obligations.observe_editor_readback(unsupported,scenario,untouched,
            browser_obligations.approved_editor_readback(unsupported,scenario,{1:'Edit'}))
        self.assertEqual(untouched,procedures)
        for _ in range(2):
            browser_obligations.observe_editor_readback(description,scenario,procedures,buttons)
        self.assertEqual(procedures[0]['steps'][:2],[initial,edit])
        self.assertNotIn(initial,procedures[0]['steps'][2:])
        shown = {'op':'expect','target':save['target'],'property':'visible','value':True}
        returned = {**shown,'target':edit['target']}
        self.assertEqual(procedures[0]['steps'][-1],shown)
        self.assertEqual(procedures[-1]['steps'],[save,edited,returned,edit,readback])

    def test_repair_reports_unexecuted_interaction_with_the_confirmed_missing_target(self):
        target = browser_obligations.current_button('Apply policy')
        check = {'op':'expect','target':target,'property':'present','value':True}
        click = {'op':'click','target':target}
        fill = {'op':'fill','target':{'by':'input','value':'editable'},'value':'Reviewed'}
        case = {'coverage':[{'source_step':1,'step_indices':[1,2,3]}]}
        evidence = {'mismatch_steps':[1],'incomplete_steps':[3],
                    'responses':[{'count':0,'actual':False},{'count':1,'actual':None},{'count':0,'actual':None}]}
        actual, = browser_plan.confirmed_mismatches(case,[check,fill,click],evidence)
        self.assertIs(actual['actual'],False)
        self.assertEqual(actual['blocked_interaction'],{'step':3,'operation':click})
        disabled_check = {**check, 'property':'enabled'}
        disabled_evidence = {**evidence, 'incomplete_steps':[2],
                             'responses':[{'count':1,'actual':False},{'count':1,'actual':None}]}
        actual, = browser_plan.confirmed_mismatches(case,[disabled_check,click],disabled_evidence)
        self.assertEqual(actual['blocked_interaction'],{'step':2,'operation':click})
        unrelated = {**click,'target':browser_obligations.current_button('Discard')}
        different_procedure = {'coverage':[{'source_step':1,'step_indices':[1,2]},
                                           {'source_step':2,'step_indices':[3]}]}
        for plan, operations, result in (
                (case,[check,fill,unrelated],evidence),
                (case,[check,fill,click],{**evidence,'incomplete_steps':[]}),
                (different_procedure,[check,fill,click],evidence)):
            actual, = browser_plan.confirmed_mismatches(plan,operations,result)
            self.assertNotIn('blocked_interaction',actual)

    def test_initial_display_is_observed_before_the_first_action(self):
        action = {'op': 'click', 'target': browser_obligations.current_button('Open cabinet')}
        display = browser_obligations.approved_initial_display('Initially, show "Cabinet secured".')
        check = {'op': 'expect', 'target': {'by': 'text', 'value': 'Cabinet secured'},
                 'property': 'visible', 'value': True}
        for steps, expected in (([check,action],[check,action]), ([action,check],[check,action,check])):
            procedures = [{'steps':steps}]
            browser_obligations.require_initial_display(display, procedures)
            self.assertEqual(procedures[0]['steps'],expected)
        self.assertIsNone(browser_obligations.approved_initial_display('After closing, show "Cabinet secured".'))

    def test_named_public_button_needs_a_real_click(self):
        scenario = {'kind':'permission','steps':['Enter without signing in'],
                    'expected':'Use "Open cabinet" without credentials.'}
        button = browser_obligations.approved_public_button(scenario, ['Open cabinet', 'Lock cabinet'])
        self.assertEqual(button,'Open cabinet')
        self.assertIsNone(browser_obligations.approved_public_button(
            {**scenario,'expected':'The cabinet status is public.'}, ['Open cabinet']))
        target = browser_obligations.current_button(button)
        check = {'op':'expect','target':target,'property':'visible','value':True}
        for steps, missing in (([check],True), ([{'op':'click','target':target},check],False)):
            self.assertEqual(bool(browser_obligations.procedure_findings(
                scenario,'',[{'source_step':1,'steps':steps}],{1:button},[],None)),missing)

    def test_button_procedure_keeps_approved_pre_click_observations(self):
        target = browser_obligations.current_button('Open cabinet')
        before = {'op':'expect','target':target,'property':'visible','value':True}
        after = {**before,'value':False}
        action = {'op':'click','target':target}
        block = {'source_step':1,'rationale':'Open the cabinet','before_click':[before],
                 'steps':[action],'observation':after}
        plan = browser_model.expand_observations({'procedures':[block]},approved_clicks={1:'Open cabinet'})
        self.assertEqual(plan['procedures'][0]['steps'],[before,action,after])
        for invalid in ({**block,'before_click':[action]}, {**block,'steps':[]}):
            with self.assertRaises(ValueError):
                browser_model.expand_observations({'procedures':[invalid]},approved_clicks={1:'Open cabinet'})

    def test_compiler_managed_procedures_accept_actions_without_model_observations(self):
        action = {'op':'reload'}
        check = {'op':'expect','target':{'by':'text','value':'Saved tag'},'property':'visible','value':True}
        block = {'source_step':1,'rationale':'Reload the page','steps':[action],'observation':None}
        managed = {1}
        plan = browser_model.expand_observations({'procedures':[block]},managed_observations=managed)
        self.assertEqual(plan['procedures'][0]['steps'],[action])
        for invalid in ({**block,'observation':check}, {**block,'steps':[action,check]},
                        {**block,'between_actions':[[check]]}, {**block,'after_observation':[check]}):
            with self.assertRaisesRegex(ValueError,'compiler-managed observations'):
                browser_model.expand_observations({'procedures':[invalid]},managed_observations=managed)

    def test_persisted_replacement_observes_old_and_new_only_after_reload(self):
        field = {'by':'label','value':'Location'}
        old_target = {'by':'text','value':'Shelf B'}
        old = {'op':'expect','target':old_target,'property':'visible','value':True}
        new = {**old,'target':{'by':'text','value':'Loading dock'}}
        absent = {**old,'property':'count','value':0}
        reload = {'op':'reload'}
        create = [{'op':'fill','target':field,'value':'Shelf B'},
                  {'op':'click','target':browser_obligations.current_button('Add asset')},old]
        edit = [{'op':'fill','target':field,'value':'Loading dock'}]
        approval = ['Create an asset','Edit it and save a different location','Reload the page']
        apply = browser_obligations.observe_persisted_replacement
        for steps in ([new,reload], [reload,new,absent]):
            planned = [{'steps':create}, {'steps':edit}, {'steps':list(steps)}]
            apply('Saving replaces the selected location.',approval,planned,[{'source_step':2}])
            self.assertEqual(planned[2]['steps'],[new,reload,new,absent] if steps[0]==new else steps)
        planned = [{'steps':create}, {'steps':edit}, {'steps':[new]}]
        apply('Saving appends a location.',approval,planned,[{'source_step':2}])
        self.assertEqual(planned[2]['steps'],[new])
        with self.assertRaisesRegex(ValueError,'actually reload'):
            apply('Saving replaces the selected location.',approval,planned,[{'source_step':2}])

    def test_approved_replacement_observes_first_value_and_rejects_early_absence(self):
        field = {'by':'input','value':'editable'}
        target = {'by':'text','value':'Pier'}
        submit = {'op':'click','target':browser_obligations.current_button('Apply location')}
        create = [{'op':'fill','target':field,'value':'Pier'},
                  {'op':'click','target':browser_obligations.current_button('Add asset')}]
        update = [{'op':'fill','target':field,'value':'Shed'},submit]
        plan = [{'steps':create},{'steps':update},{'steps':[{'op':'reload'}]}]
        apply = browser_obligations.observe_persisted_replacement
        description = 'Saving replaces the selected location.'
        procedures = ['Create one location','Edit it and save a different value','Reload the page']
        transition = {'source_step':2,'submit':'Apply location'}
        apply(description,procedures,plan,[transition],creation_visible=True)
        self.assertEqual(create[-1],{'op':'expect','target':target,'property':'visible','value':True})
        absent = {'op':'expect','target':target,'property':'count','value':0}
        self.assertEqual(update[-1],absent)
        self.assertEqual(plan[2]['steps'][-1],absent)
        update.insert(1,absent)
        with self.assertRaisesRegex(ValueError,'after clicking'):
            apply(description,procedures,plan,[transition],creation_visible=True)

    def test_single_record_edit_checkpoints_use_the_operated_input_and_committed_values(self):
        description = ('Label the tag input Asset tag. Provide an Add asset button. Each saved tag is visible '
                       'with its own Revise and Delete buttons. Revise puts the selected label in Asset tag '
                       'and enables an Apply label button. Saving replaces the selected label.')
        procedures = ['Create one tag','Revise it and save a different label','Reload the page',
                      'Delete the remaining tag and reload again']
        expected = ('The original label is visible after creation. The replacement survives a refresh. '
                    'Deletion leaves the list empty after a refresh.')
        actions = browser_obligations.approved_screen_actions(description,procedures,[])
        transitions = browser_obligations.approved_editor_transitions(description,procedures)
        checkpoints = browser_obligations.approved_edit_checkpoints(description, expected, actions, transitions)
        self.assertEqual(checkpoints,{'create':1,'edit':2,'reload':3,'buttons':['Revise','Delete'],'delete':4})
        self.assertIsNone(browser_obligations.approved_edit_checkpoints(
            description, expected + ' The list is visible while editing.',actions,transitions))
        field = {'by':'input','value':'editable'}
        old = {'by':'text','value':'Pier'}
        new = {'by':'text','value':'Shed'}
        def fill(value):
            return {'op':'fill','target':field,'value':value}
        def click(name):
            return {'op':'click','target':browser_obligations.current_button(name)}
        def observe(target,prop,value):
            return {'op':'expect','target':target,'property':prop,'value':value}
        create = [fill('Pier'),click('Add asset'),observe(old,'visible',True)]
        edit = [click('Revise'),fill('Shed'),click('Apply label'),observe(new,'visible',True)]
        reload = [{'op':'reload'},observe(new,'visible',True)]
        delete = [click('Delete'),{'op':'reload'}]
        blocks = [{'source_step':i,'steps':steps} for i,steps in enumerate((create,edit,reload,delete),1)]
        browser_obligations.observe_editor_transition(transitions[0],edit)
        browser_obligations.observe_persisted_replacement(
            description,procedures,blocks,transitions,creation_visible=True,checkpoints=checkpoints)
        self.assertEqual(create[2:4],[observe(browser_obligations.current_button(name),'present',True)
                                     for name in ('Revise','Delete')])
        self.assertEqual(edit[2],observe(field,'value','Pier'))
        self.assertEqual(edit[-1],observe(old,'count',0))
        self.assertEqual(reload[-1],observe(old,'count',0))
        self.assertEqual(delete[2:],[observe(delete[0]['target'],'count',0),observe(new,'count',0)])
        scenario = {'kind':'normal','steps':procedures,'expected':expected}
        conditions = browser_model.expected_conditions(scenario,description)
        linked = browser_model.link_managed_evidence(conditions,blocks,{4})
        self.assertEqual(linked[-1]['required_observations'],[{'source_step':4,'step_index':3},
                                                             {'source_step':4,'step_index':4}])
        review = browser_model.review_schema({'procedures':blocks},scenario,approved_conditions=linked)
        covered,failed = review['properties']['expected_conditions']['prefixItems'][-1]['anyOf']
        citations = covered['properties']['observations']
        self.assertEqual(citations['minItems'],2)
        self.assertEqual([ref['properties']['step_index']['const'] for ref in citations['prefixItems']],[3,4])
        self.assertIn('missing',failed['properties']['status']['enum'])

    def test_explicit_button_procedure_and_dynamic_name_require_ordered_actions(self):
        scenario = {'kind':'normal','steps':['Click Open settings','Set the weight'],
                    'expected':'The settings can be edited.'}
        approval = 'Label the weight input Weight.'
        inventory = {'controls':[{'role':'button'}]}
        clicks = browser_obligations.approved_button_clicks(approval,scenario['steps'],['Open settings'])
        names = browser_obligations.approved_control_names(approval,scenario['steps'])
        open_editor = {'op':'click','target':browser_obligations.current_button('Open settings')}
        name = {'op':'expect','target':{'by':'input','value':'editable'},
                'property':'accessible_name','value':'Weight'}
        good = [{'source_step':1,'steps':[open_editor]}, {'source_step':2,'steps':[name]}]
        misplaced = [{'source_step':1,'steps':[]}, {'source_step':2,'steps':[name,open_editor]}]
        findings = browser_obligations.procedure_findings
        self.assertEqual(clicks,{1:'Open settings'})
        self.assertEqual(findings(scenario,approval,good,clicks,names,inventory),[])
        self.assertEqual([row['source_step'] for row in findings(
            scenario,approval,misplaced,clicks,names,inventory)],[1,2])
        self.assertEqual([row['source_step'] for row in findings(
            scenario,approval,misplaced,clicks,names,{**inventory,'truncated':True})],[1])

    def test_approved_screen_actions_keep_context_and_operation_order(self):
        procedures = ['Click Close panel on the initially closed screen', 'Click Close panel again',
                      'Without signing in, enter "Rack 7" in Storage code and click Save asset',
                      'Click Remove asset and refresh the page', 'Send GET /assets',
                      'Click Save asset or Remove asset']
        actions = browser_obligations.approved_screen_actions(
            '', procedures, ['Close panel','Save asset','Remove asset'])
        close = {'op':'click','name':'Close panel'}
        save = {'op':'click','name':'Save asset'}
        fill = {'op':'fill','field':'Storage code','value':'Rack 7'}
        remove = {'op':'click','name':'Remove asset'}
        reload = {'op':'reload'}
        self.assertEqual(actions,{1:[{**close,'before':'on the initially closed screen'}],
                                  2:[close],3:[fill,save],4:[remove,reload]})
        apply = lambda name: {'op':'click','target':browser_obligations.current_button(name)}
        typed_fill = {'op':'fill','target':{'by':'label','value':'Storage code'},'value':'Rack 7'}
        hidden = {'op':'expect','target':{'by':'role','value':'dialog'},'property':'visible','value':False}
        blocks = [{'source_step':1,'steps':[hidden,apply('Close panel')]},
                  {'source_step':2,'steps':[apply('Close panel')]},
                  {'source_step':3,'steps':[typed_fill,apply('Save asset')]},
                  {'source_step':4,'steps':[apply('Remove asset'),reload]},
                  {'source_step':5,'steps':[{'op':'http'}]}]
        check = browser_obligations.screen_action_findings
        self.assertEqual(check(actions,blocks),[])
        for index, wrong in ((0,[apply('Close panel'),hidden]), (1,[reload,{'op':'http'}]),
                             (2,[apply('Save asset'),typed_fill]),
                             (2,[{**typed_fill,'value':'Rack 8'},apply('Save asset')]),
                             (3,[reload,apply('Remove asset')])):
            candidate = copy.deepcopy(blocks)
            candidate[index]['steps'] = wrong
            self.assertEqual([row['source_step'] for row in check(actions,candidate)],[index+1])

    def test_browser_proposal_retries_action_substitution_and_limits_operation_schema(self):
        approved = document()
        requirement = approved['content']['requirements'][0]
        requirement['scenarios'] = [{'kind':'normal','steps':['Enter 2 in Amount and click Add'],
                                     'expected':'The value becomes 2.'}]
        target = {'by':'role','value':'button','name':'Add','bind':None}
        interface = {'controls':[{'role':'button','aria_label':'','label':'','visible_text':'Add'}]}
        check = copy.deepcopy(PLAN['cases'][0]['steps'][4])
        first = {'op':'fill','target':{'by':'label','value':'Amount'},'value':'2'}
        submit = {'op':'click','target':target}
        entered = {'op':'expect','target':first['target'],'property':'value','value':'2'}
        block = {'source_step':1,'rationale':'Submit and observe the amount',
                 'steps':[first,submit],'between_actions':[[entered]],'observation':check}
        answer = {'id':'REQ-001:1','procedures':[block]}
        wrong = {'id':answer['id'],'procedures':[{**block,'steps':[{'op':'reload'}],'between_actions':[[]]}]}
        del wrong['procedures'][0]['between_actions']
        ref = {'source_step':1,'step_index':4}
        review_answer = {'procedures':[{'source_step':1,'status':'covered','checked_steps':[4],'reason':'Observed value'}],
                         'expected_conditions':[{'condition_index':1,'scope':'specific','status':'covered',
                                                 'reason':'Observed value','observations':[ref]}]}
        with patch.object(code_model,'request_json',side_effect=[wrong,answer,review_answer]) as client:
            case, = browser_model.generate(approved,ui_interface=interface)['cases']
        self.assertEqual([step['op'] for step in case['steps']], ['fill','expect','click','expect'])
        first_request = client.call_args_list[0]
        properties = first_request.kwargs['schema']['anyOf'][0]['properties']['procedures']['prefixItems'][0]['properties']
        self.assertEqual(properties['steps']['prefixItems'][0]['properties']['value']['const'],'2')
        self.assertEqual(properties['steps']['prefixItems'][1]['properties']['target']['properties']['name']['enum'],['Add'])
        self.assertEqual(properties['observation'],{'$ref':'#/$defs/Expect'})
        feedback = client.call_args_list[1].args[1]['previous_proposal']['findings']
        self.assertEqual([(row['source_step'], row['status']) for row in feedback],[(1,'contradictory')])

    def test_blank_record_submission_observes_records_instead_of_list_container(self):
        scenario = {'kind':'exception','steps':['Submit a blank item'],
                    'expected':'A warning is visible and no item is saved.'}
        approval = 'Each saved ticket is visible with its own Archive button.'
        check = {'op':'expect','target':browser_obligations.current_button('Archive'),'property':'count','value':0}
        fill = {'op':'fill','target':{'by':'input','value':'editable'},'value':''}
        submit = {'op':'click','target':browser_obligations.current_button('File ticket')}
        list_count = {**check,'target':{'by':'role','value':'list'}}
        row = {'source_step':1,'steps':[fill,submit,check]}
        findings = browser_obligations.procedure_findings
        self.assertEqual(findings(scenario,approval,[row],{},[],None),[])
        for wrong in ([submit,check],[fill,check,submit],[fill,submit,list_count]):
            self.assertEqual(len(findings(scenario,approval,[{**row,'steps':wrong}],{},[],None)),1)
        self.assertEqual(findings({**scenario,'kind':'normal','expected':'There are two lists.'},
                                  approval,[{**row,'steps':[list_count]}],{},[],None),[])

    def test_blank_submission_compiles_message_and_saved_item_count_after_submit(self):
        scenario = {'kind':'exception','steps':['Leave Permit empty and click File permit'],
                    'expected':'Provide a permit code is visible and no permit is saved.'}
        description = ('Use the "File permit" button. Each saved permit is visible with its own Withdraw button. '
                       'Show the visible message "Provide a permit code" for an empty submission.')
        doc = document()
        doc['content']['requirements'][0].update(description=description,scenarios=[scenario])
        fill = {'op':'fill','target':{'by':'label','value':'Permit'},'value':''}
        submit = {'op':'click','target':browser_obligations.current_button('File permit')}
        message = {'op':'expect','target':{'by':'text','value':'Provide a permit code'},'property':'visible','value':True}
        records = {'op':'expect','target':browser_obligations.current_button('Withdraw'),'property':'count','value':0}
        proposed = {'id':'REQ-001:1','procedures':[{'source_step':1,'rationale':'Submit an empty permit',
                                                  'steps':[fill,submit],'observation':None}]}
        refs = [{'source_step':1,'step_index':step} for step in (3,4)]
        condition = {'condition_index':1,'scope':'specific','status':'covered','reason':'Message and no permit',
                     'observations':refs}
        reviewed = {'procedures':[{'source_step':1,'status':'covered','checked_steps':[3,4],
                                   'reason':'Both outcomes follow the submission'}], 'expected_conditions':[condition]}
        partial = {**reviewed,'expected_conditions':[{**condition,'observations':refs[:1]}]}
        with patch.object(code_model,'request_json',side_effect=[proposed,partial,proposed,reviewed]) as client:
            result = browser_model.generate(doc)
        self.assertEqual(result['cases'][0]['steps'],[fill,submit,message,records])
        proposal_request, review_request, retry, _ = client.call_args_list
        schema = proposal_request.kwargs['schema']['anyOf'][0]['properties']['procedures']['prefixItems'][0]['properties']
        self.assertEqual(schema['observation'],{'type':'null'})
        self.assertIs(schema['steps']['items'],False)
        self.assertNotIn('between_actions',schema)
        self.assertEqual(review_request.args[1]['approved_expected_conditions'][0]['required_observations'],refs)
        self.assertEqual(retry.args[1]['previous_proposal']['findings'][0]['condition_index'],1)
        approved = review_request.args[1]['approved_expected_conditions']
        list_count = {**records,'target':{'by':'role','value':'list'}}
        for steps in ([fill,records,submit,message], [fill,submit,message,list_count], [fill,submit,records]):
            self.assertEqual(browser_model.observation_findings(approved,{'procedures':[{'steps':steps}]}),[1])
        actions = browser_obligations.approved_screen_actions(description,scenario['steps'],[])
        extra = {**scenario,'expected':scenario['expected']+' The form remains open.'}
        self.assertNotIn('blank_submission_observation',browser_model.expected_conditions(extra,description,screen_actions=actions)[0])

    def test_public_creation_requires_post_submit_display_of_the_same_sample(self):
        scenario = {'kind':'permission','steps':['Open without credentials and create a parcel'],
                    'expected':'The parcel is visible without entering credentials.'}
        description = 'Label the parcel input Parcel code. Provide an Add parcel button.'
        doc = document()
        doc['content']['requirements'][0].update(description=description,scenarios=[scenario])
        target = {'by':'input','value':'editable'}
        fill = {'op':'fill','target':target,'value':'P-680'}
        submit = {'op':'click','target':browser_obligations.current_button('Add parcel')}
        shown = {'op':'expect','target':{'by':'text','value':'P-680'},'property':'visible','value':True}
        proposed = {'id':'REQ-001:1','access':'public','procedures':[{'source_step':1,'rationale':'Add a parcel',
            'steps':[fill,submit],'observation':None,'name_observations':[{'after_step':0,'target':target}]}]}
        refs = [{'source_step':1,'step_index':4}]
        reviewed = {'procedures':[{'source_step':1,'status':'covered','checked_steps':[1,4],
                                   'reason':'Public add and its output'}], 'expected_conditions':[
                       {'condition_index':1,'scope':'specific','status':'covered','reason':'The submitted parcel is shown',
                        'observations':refs}]}
        with patch.object(code_model,'request_json',side_effect=[proposed,reviewed]) as client:
            case = browser_model.generate(doc)['cases'][0]
        self.assertEqual(case['access'],'public')
        self.assertEqual(case['steps'][1:],[fill,submit,shown])
        approval = client.call_args_list[1].args[1]['approved_expected_conditions']
        self.assertEqual(approval[0]['required_observations'],refs)
        for steps in ([fill,shown,submit], [fill,submit,{**shown,'target':{'by':'text','value':'P-681'}}]):
            self.assertEqual(browser_model.observation_findings(approval,{'procedures':[{'steps':steps}]}),[1])

    def test_empty_records_requires_same_item_marker_and_record_after_reload(self):
        scenario = {'steps':['Create an entry', 'Remove the entry and reload'],
                    'expected':'The list is empty after a reload.'}
        description = 'Each saved entry is visible with its own Remove button.'
        condition, = browser_model.expected_conditions(scenario,description)
        button = {'by':'role','value':'button','name':'Remove'}
        record = {'by':'text','value':'Sample asset'}
        first = {'steps':[{'op':'fill','target':{'by':'input','value':'editable'},'value':'Sample asset'},
                          {'op':'expect','target':record,'property':'visible','value':True}]}
        removal = {'op':'click','target':button}
        marker = {'op':'expect','target':button,'property':'count','value':0}
        item = {**marker,'target':record}
        reload = {'op':'reload'}
        for steps, expected in (([removal,reload,marker,item],[]),
                                ([removal,reload,marker],[1]),
                                ([removal,marker,item,reload],[1]),
                                ([reload,marker,item],[1]),
                                ([removal,reload,{**marker,'target':{'by':'role','value':'list'}},item],[1])):
            candidate = {'procedures':[first,{'steps':steps}]}
            self.assertEqual(browser_model.observation_findings([condition],candidate),expected)

    def test_dynamic_editable_reads_use_same_lookup_as_proposed_fill(self):
        editable = {'by':'input','value':'editable'}
        observed = {'op':'expect','property':'value','target':{'by':'label','value':'Reference'},'value':'A'}
        name = {'op':'expect','property':'accessible_name','target':{'by':'role','value':'textbox'},
                'value':'Reference'}
        fill = {'op':'fill','target':editable,'value':'B'}
        named_fill = {**fill,'target':{'by':'role','value':'textbox','name':'Reference'}}
        other_fill = {**fill,'target':{'by':'label','value':'Other'}}
        for controls, description, chosen_fill, aligned in (
            ([], 'Label the input Reference.', fill, True),
            ([], 'Label the input Reference.', named_fill, True),
            ([], 'Label the input Reference.', other_fill, False),
            ([{'role':'textbox'}], 'Label the input Reference.', fill, False),
            ([], 'Use a textbox labelled Reference.', fill, False),
        ):
            steps = copy.deepcopy([observed, name, chosen_fill])
            browser_obligations.align_editable_observations(
                [{'value':'Reference'}], [{'steps':steps}], description, {'controls':controls})
            expected = [editable, editable] if aligned else [observed['target'], name['target']]
            self.assertEqual([step['target'] for step in steps[:2]], expected)
            self.assertEqual(steps[2]['target'],editable if aligned else chosen_fill['target'])
        opener = {'op':'click','target':browser_obligations.current_button('Revise')}
        hidden = {'op':'expect','property':'visible','target':editable,'value':False}
        steps = copy.deepcopy([observed,hidden,opener,name,named_fill])
        browser_obligations.align_editable_observations(
            [{'value':'Reference'}], [{'steps':steps}], 'Label the input Reference.', {'controls':[]}, 'Revise')
        self.assertEqual(steps[:3],[hidden,opener,{**observed,'target':editable}])

    def test_rejected_submission_reads_approved_display_before_and_after(self):
        description = "초기에는 '공개 범위 전체'를 표시한다."
        scenario = {'steps': ['범위 편집을 누른다', '이름을 비운다', '변경 저장을 누른다'],
                    'expected': '이름을 확인하세요. 확정된 공개 범위 전체와 편집 상태가 유지된다.'}
        conditions = browser_model.expected_conditions(scenario, description)
        obligation = conditions[1]['retained_display_observation']
        button = browser_obligations.current_button('변경 저장')
        blocks = [{'steps': []},
                  {'steps': [{'op': 'fill', 'target': {'by': 'input', 'value': 'editable'}, 'value': ''}]},
                  {'steps': [{'op': 'click', 'target': button}]}]
        browser_obligations.observe_retained_display(obligation, blocks)
        self.assertEqual(blocks[0]['steps'][0]['property'], 'visible')
        self.assertEqual(blocks[2]['steps'][-1], {'op': 'expect', 'property': 'count', 'value': 1,
                                                 'target': {'by': 'text', 'value': '공개 범위 전체'}})
        self.assertTrue(browser_obligations.observes_retained_display(
            obligation, blocks, [{'source_step': 3, 'step_index': 2}]))
        self.assertFalse(browser_obligations.observes_retained_display(
            obligation, blocks, [{'source_step': 1, 'step_index': 1}]))
        bad = copy.deepcopy(blocks)
        bad[2]['steps'][0]['target']['name'] = '창 닫기'
        with self.assertRaisesRegex(ValueError, 'approved submission button'):
            browser_obligations.observe_retained_display(obligation, bad)
        self.assertNotIn('retained_display_observation', browser_model.expected_conditions(
            scenario, "초기에는 '공개 범위 일부'를 표시한다.")[1])

    def test_retained_edit_compiles_distinct_post_submit_observations(self):
        scenario = {'kind':'exception','steps':['범위 편집을 누른다','별칭을 비운다','변경 저장을 누른다'],
                    'expected':'별칭을 입력하세요. 문구가 표시되며 확정된 공개 범위 전체와 편집 상태가 유지된다.'}
        description = ("초기에는 '공개 범위 전체'를 표시한다. 편집 조작 이름은 정확히 '범위 편집'이다. "
                       "입력의 접근 가능한 이름은 정확히 '별칭'이다. 제출 조작 이름은 정확히 '변경 저장'이다. "
                       "빈 값은 '별칭을 입력하세요.'를 표시한다.")
        doc = document()
        doc['content']['requirements'][0].update(description=description,scenarios=[scenario])
        field = {'by':'input','value':'editable'}
        first = {'op':'click','target':browser_obligations.current_button('범위 편집')}
        clear = {'op':'fill','target':field,'value':''}
        last = {'op':'click','target':browser_obligations.current_button('변경 저장')}
        proposed = {'id':'REQ-001:1','procedures':[
            {'source_step':i,'rationale':text,'steps':[step],'observation':None}
            for i,(text,step) in enumerate(zip(scenario['steps'],[first,clear,last]),1)]}
        proposed['procedures'][1]['name_observations'] = [{'after_step':0,'target':field}]
        refs = [{'source_step':3,'step_index':position} for position in (2,3,4)]
        outcome = {'condition_index':1,'scope':'specific','status':'covered','reason':'세 가지 결과 확인','observations':refs}
        reviewed = {'procedures':[{'source_step':i,'status':'covered','reason':'승인된 조작과 결과', 'checked_steps':checks}
                                  for i,checks in enumerate(([1,3],[1,3],[2,3,4]),1)],
                    'expected_conditions':[outcome]}
        incomplete = {**reviewed,'expected_conditions':[{**outcome,'observations':refs[:-1]}]}
        with patch.object(code_model,'request_json',side_effect=[proposed,incomplete,proposed,reviewed]) as client:
            case, = browser_model.generate(doc)['cases']
        self.assertEqual([s['op'] for s in case['steps']],['expect','click','expect','expect','fill','expect',
                                                         'click','expect','expect','expect'])
        message, retained, editing = case['steps'][-3:]
        self.assertEqual(message['target'],{'by':'text','value':'별칭을 입력하세요.'})
        self.assertEqual((retained['target']['value'],retained['property'],retained['value']),('공개 범위 전체','count',1))
        self.assertEqual(editing, {'op':'expect','target':field,'property':'visible','value':True})
        proposal_call, review_call, retry_call, _ = client.call_args_list
        entries = proposal_call.kwargs['schema']['anyOf'][0]['properties']['procedures']['prefixItems']
        self.assertTrue(all(entry['properties']['observation']=={'type':'null'} for entry in entries))
        names = entries[1]['properties']['name_observations']['items']['properties']
        self.assertEqual(names['after_step']['const'],0)
        approved = review_call.args[1]['approved_expected_conditions']
        self.assertEqual(approved[0]['required_observations'],refs)
        self.assertEqual(retry_call.args[1]['previous_proposal']['findings'][0]['condition_index'],1)
        actions = browser_obligations.approved_screen_actions(description,scenario['steps'],[])
        extra = {**scenario,'expected':scenario['expected']+' 뒤로 버튼은 표시된다.'}
        self.assertNotIn('retained_edit_observation',browser_model.expected_conditions(extra,description,screen_actions=actions)[0])

    def test_localized_clear_and_submit_bind_only_approved_controls(self):
        description = "적용 조작 이름은 정확히 '수량 반영'이다."
        procedures = ['수량에 12를 입력한다','수량을 비운다','수량 반영을 누른다','새로고침한다','승인되지 않은 버튼을 누른다']
        self.assertEqual(browser_obligations.approved_screen_actions(description,procedures,[]), {
            1:[{'op':'fill','field':'수량','value':'12'}], 2:[{'op':'fill','field':'수량','value':''}],
            3:[{'op':'click','name':'수량 반영'}], 4:[{'op':'reload'}]})

    def test_declared_editor_sequence_rejects_unrelated_operations_and_empty_replacement(self):
        description = 'Revise puts the selected name in Category and enables an Apply update button.'
        procedures = ['Open the board', 'Revise it and save a different name', 'Reload the page']
        actions = browser_obligations.approved_screen_actions(description,procedures,[])
        self.assertEqual(actions[2],[{'op':'click','name':'Revise'},
                                    {'op':'fill','field':'Category','nonblank':True},
                                    {'op':'click','name':'Apply update','current':True}])
        opening, submit = [{'op':'click','target':browser_obligations.current_button(name)}
                           for name in ('Revise','Apply update')]
        fill = {'op':'fill','target':{'by':'role','value':'textbox'},'value':'Updated'}
        check = browser_obligations.screen_action_findings
        self.assertEqual(check(actions,[{'source_step':2,'steps':[opening,fill,submit]}]),[])
        for steps in ([opening,submit,fill], [opening,{**fill,'value':' '},submit],
                      [opening,fill,{'op':'reload'},submit], [opening,fill,{**submit,'target':{**submit['target'],'bind':'initial'}}]):
            self.assertEqual([r['source_step'] for r in check(actions,[{'source_step':2,'steps':steps}])],[2])

    def test_single_declared_form_links_create_blank_and_delete(self):
        description = 'Label the crate input Crate code. Provide an Add crate button. Each saved crate is visible with its own Delete button.'
        procedures = ['Create one crate','Attempt to add a blank crate',
                      'Open without credentials and add a crate','Delete the remaining crate and reload again']
        create = [{'op':'fill','field':'Crate code','nonblank':True},{'op':'click','name':'Add crate'}]
        actions = browser_obligations.approved_screen_actions(description,procedures,[])
        self.assertEqual(actions,{1:create,2:[{'op':'fill','field':'Crate code','value':''},create[1]],
                                  3:create,4:[{'op':'click','name':'Delete','current':True},{'op':'reload'}]})
        ambiguous = description + ' Provide an Add return crate button.'
        self.assertEqual(browser_obligations.approved_screen_actions(ambiguous,procedures,[]),{})

    def test_public_screen_and_declared_editable_keep_explicit_scope(self):
        public = {'kind':'permission','steps':['인증 없이 작업 화면을 연다'],
                  'expected':'로그인 없이 작업 열기를 사용할 수 있다.'}
        actions = {}
        button = browser_obligations.approved_public_button(public,['작업 열기'])
        browser_obligations.link_public_open(actions,public,button)
        self.assertEqual(actions,{1:[{'op':'click','name':'작업 열기'}]})
        fill = {'op':'fill','field':'Product code','value':''}
        actions = {1:[fill]}
        browser_obligations.link_independent_input(actions,[{'value':'Product code'}],
                                                  {'controls':[{'role':'searchbox'}]})
        self.assertTrue(fill['editable'])
        wrong = {'op':'fill','target':{'by':'label','value':'Product code:'},'value':''}
        right = {**wrong,'target':{'by':'input','value':'editable'}}
        check = browser_obligations.screen_action_findings
        self.assertTrue(check(actions,[{'source_step':1,'steps':[wrong]}]))
        self.assertFalse(check(actions,[{'source_step':1,'steps':[right]}]))

    def test_editor_transition_requires_current_submit_after_approved_open(self):
        description = 'Revise puts the selected name in Category and enables an Apply update button.'
        obligation, = browser_obligations.approved_editor_transitions(
            description, ['Make a category', 'Revise it and save a different name'])
        opening, submit = [{'op': 'click', 'target': browser_obligations.current_button(name)}
                           for name in ('Revise', 'Apply update')]
        fill = {'op': 'fill', 'target': {'by': 'input', 'value': 'editable'}, 'value': 'New category'}
        for bad in ([opening, submit], [fill, submit], [submit, opening, fill]):
            with self.assertRaisesRegex(ValueError, 'approved editor'):
                browser_obligations.observe_editor_transition(obligation, bad)
        steps = [opening, fill, submit]
        browser_obligations.observe_editor_transition(obligation, steps)
        self.assertEqual(steps[1], {'op': 'expect', 'target': submit['target'],
                                    'property': 'present', 'value': True})
        self.assertEqual(browser_obligations.approved_editor_transitions(description, ['Inspect changes']), [])

    def test_accessible_name_requires_independent_control_lookup(self):
        step = {'op':'expect','property':'accessible_name','value':'Amount',
                'target':{'by':'role','value':'spinbutton'}}
        self.assertEqual(browser_plan.Expect.model_validate(step).value, 'Amount')
        for target in ({'by':'label','value':'Amount'}, {'by':'role','value':'spinbutton','name':'Amount'},
                       {'by':'role','value':'heading'}):
            with self.assertRaisesRegex(ValueError,'without a name filter'):
                browser_plan.Expect.model_validate({**step,'target':target})

    def test_new_plan_rejects_named_lookup_of_the_observed_control(self):
        scenario = {'kind':'normal','steps':['Set the delivery destination']}
        field = {'by':'role','value':'textbox'}
        name = {'op':'expect','target':field,'property':'accessible_name','value':'Destination'}
        visible = {'op':'expect','target':{**field,'name':'Destination:'},'property':'visible','value':True}
        fill = {'op':'fill','target':{**field,'name':'Destination:'},'value':'East'}
        value = {'op':'expect','target':field,'property':'value','value':'East'}
        candidate = {'id':'REQ-001:1','procedures':[
            {'source_step':1,'rationale':'Set and read back the destination','steps':[]}]}
        steps = candidate['procedures'][0]
        for operations in ([name,visible,fill,value], [visible,name,{**fill,'target':field},value],
                           [name,{**fill,'target':{**field,'name':'Destination'}},value],
                           [{**name,'target':{'by':'input','value':'editable'}},fill,value]):
            steps['steps'] = operations
            with self.assertRaisesRegex(ValueError, 'without a name filter'):
                browser_model.compile_case(candidate,candidate['id'],scenario)

        # A different region or a new screen can provide a genuinely different textbox.
        shipping = {'by':'role','value':'region','name':'Shipping'}
        contact = {'by':'role','value':'region','name':'Contact'}
        steps['steps'] = [{**name,'within':shipping}, {**fill,'within':contact},
                          {**value,'within':contact}]
        self.assertEqual(browser_model.compile_case(candidate,candidate['id'],scenario)['steps'], steps['steps'])
        steps['steps'] = [name,{'op':'reload'},fill,value]
        self.assertEqual(browser_model.compile_case(candidate,candidate['id'],scenario)['steps'], steps['steps'])

    def test_planner_schema_and_review_preserve_accessible_name_observation(self):
        plan = copy.deepcopy(PLAN)
        check = {'op':'expect','property':'accessible_name','value':'Amount',
                 'target':{'by':'role','value':'spinbutton'}}
        plan['cases'][0]['steps'][1] = check
        answers = [answer for case in plan['cases'] for answer in (model_proposal(case),review(case))]
        with patch.object(code_model,'request_json', side_effect=answers) as request:
            self.assertEqual(browser_model.generate(document()), plan)
        schema = request.call_args_list[0].kwargs['schema']
        variant = next(v for v in schema['$defs']['Expect']['anyOf']
                       if v['properties']['property'].get('enum') == ['accessible_name'])
        by_role, by_input = variant['properties']['target']['anyOf']
        self.assertNotIn('name', by_role['properties'])
        self.assertEqual(by_input,{'$ref':'#/$defs/EditableInput'})
        check_for_review = request.call_args_list[1].args[1]['case']['procedures'][0]['steps'][1]
        self.assertEqual(check_for_review['property'], 'accessible_name')
        self.assertEqual(check_for_review['value'], 'Amount')

    def test_approved_control_name_must_be_observed_and_cited_in_its_procedure(self):
        approved = document()
        requirement = approved['content']['requirements'][0]
        scenario = requirement['scenarios'][0]
        scenario['steps'][1] = 'Enter 2 in Amount and click Add twice'
        requirement['scenarios'] = [scenario]
        requirement['description'] += ' Label the amount input "Amount".'
        case = copy.deepcopy(PLAN['cases'][0])
        without_name = model_proposal(case)
        check = {'op':'expect','property':'accessible_name','value':'Amount',
                 'target':{'by':'role','value':'spinbutton'}}
        wrong_value = copy.deepcopy(without_name)
        wrong_value['procedures'][1]['steps'].insert(0, {**check, 'value':'Amount:'})
        wrong_procedure = copy.deepcopy(without_name)
        wrong_procedure['procedures'][0]['steps'].insert(0, check)
        for answer in (without_name, wrong_value, wrong_procedure):
            with self.subTest(answer=answer), patch.object(code_model, 'request_json',
                                                           side_effect=[answer, answer]) as request:
                with self.assertRaisesRegex(model.ModelError, 'Observe and cite accessible_name'):
                    browser_model.generate(approved)
                feedback = request.call_args_list[1].args[1]['previous_proposal']
                self.assertEqual(feedback['findings'][0]['source_step'], 2)

        case['steps'].insert(2, check)
        case['coverage'][1]['step_indices'] = list(range(3, 9))
        case['coverage'][2]['step_indices'] = [9, 10, 11]
        good_review = review(case)
        bad_review = copy.deepcopy(good_review)
        bad_review['procedures'][1]['checked_steps'].remove(1)
        answer = model_proposal(case)
        del answer['procedures'][1]['steps'][0]
        answer['procedures'][1]['name_observations'] = [{'after_step':0,'target':check['target']}]
        with patch.object(code_model, 'request_json', side_effect=[answer, bad_review, answer, good_review]) as request:
            self.assertEqual(browser_model.generate(approved)['cases'], [case])
        entries = request.call_args_list[0].kwargs['schema']['anyOf'][0]['properties']['procedures']['prefixItems']
        self.assertNotIn('name_observations',entries[0]['properties'])
        self.assertIn('name_observations',entries[1]['required'])
        self.assertEqual(entries[1]['properties']['name_observations']['minItems'],1)

    def test_structured_name_check_is_inserted_after_the_selected_action(self):
        target = {'by':'role','value':'textbox'}
        opening = {'op':'click','target':{'by':'role','value':'button','name':'Open'}}
        typing = {'op':'fill','target':target,'value':'sample'}
        end = {'op':'expect','target':target,'property':'value','value':'sample'}
        check = {'after_step':1,'target':target,'within':{'by':'role','value':'dialog'}}
        answer = {'procedures':[{'source_step':1,'rationale':'Open and enter a sample',
                                 'steps':[opening,typing],'name_observations':[check],'observation':end}]}
        names = [{'source_step':1,'value':'Reference'}]
        steps = browser_model.expand_observations(answer,names)['procedures'][0]['steps']
        self.assertEqual(steps,[opening,{'op':'expect','target':target,'within':check['within'],
                                       'property':'accessible_name','value':'Reference'},typing,end])
        check['after_step'] = 3
        with self.assertRaisesRegex(ValueError, 'position within its steps'):
            browser_model.expand_observations(answer,names)

    def test_control_name_obligations_require_an_explicit_name_and_relevant_procedure(self):
        names = browser_obligations.approved_control_names
        text = '설정 입력란의 접근 가능한 이름은 정확히 ‘예약 시간:’이다.'
        procedures = ['설정을 연다', '예약 시간:에 30을 입력한다']
        self.assertEqual(names(text, procedures), [
            {'source_step':2, 'value':'예약 시간:', 'approved_text':'입력란의 접근 가능한 이름은 정확히 ‘예약 시간:’'}])
        self.assertEqual(names(text, ['시간 정보를 조회한다']), [])
        self.assertEqual(names('Enter the reservation time in the input.', procedures), [])
        self.assertEqual(names('Label the recipient field with the selected contact name.', ['Enter a recipient']), [])
        self.assertEqual(names('Label the recipient field Delivery recipient.', ['Enter a recipient'])[0]['value'],
                         'Delivery recipient')

    def test_review_distinguishes_explicit_event_checkpoints_from_invariants(self):
        case = PLAN['cases'][0]
        candidate = proposal(case)
        scenario = copy.deepcopy(document()['content']['requirements'][0]['scenarios'][0])
        scenario['expected'] = ('The confirmation appears after submission, the draft survives refresh, '
                                'and the notification disappears after deletion.')
        fields = browser_model.review_schema(candidate,scenario)['properties']['expected_conditions']['prefixItems']
        self.assertEqual(fields[0]['properties']['scope']['const'],'specific')
        assessment = review(case)
        assessment['expected_conditions'] = assessment['expected_conditions'][:1]
        browser_model.validate_review(assessment,candidate,scenario)
        assessment['expected_conditions'][0]['scope'] = 'throughout'
        with self.assertRaisesRegex(ValueError,'event checkpoints'):
            browser_model.validate_review(assessment,candidate,scenario)
        for expected in ('The warning is always visible after submission.',
                         'The warning is always visible, and the draft survives refresh.',
                         'The drawer opens and the warning appears after saving.'):
            scenario['expected'] = expected
            fields = browser_model.review_schema(candidate,scenario)['properties']['expected_conditions']['prefixItems']
            self.assertEqual(fields[0]['properties']['scope']['enum'],['specific','throughout'])

    def test_screen_checkpoints_require_state_and_control_observations_before_the_next_action(self):
        scenario = {'kind': 'normal', 'steps': ['Open the setup screen', 'Click Next', 'Click Back'],
                    'expected': 'Initially Choose a file → after clicking Next, Preview ready → after clicking Back, Choose a file'}
        conditions = browser_model.expected_conditions(
            scenario, 'The "Export" button is enabled only when "Preview ready" is displayed.')
        self.assertEqual([condition['scope'] for condition in conditions], ['specific', 'specific'])

        def expect_state(text):
            return {'op': 'expect', 'target': {'by': 'text', 'value': text}, 'property': 'visible', 'value': True}

        def button(name):
            return {'by': 'role', 'value': 'button', 'name': name}

        def expect_export(enabled):
            return {'op': 'expect', 'target': button('Export'), 'property': 'enabled', 'value': enabled}

        steps = [[expect_state('Choose a file')],
                 [{'op': 'click', 'target': button('Next')}, expect_state('Preview ready')],
                 [{'op': 'click', 'target': button('Back')}, expect_state('Choose a file')]]
        candidate = {'procedures': [{'source_step': i, 'steps': block} for i, block in enumerate(steps, 1)]}
        browser_obligations.add_checkpoint_controls(conditions, candidate['procedures'])
        self.assertEqual([block[-1] for block in steps], [expect_export(False), expect_export(True), expect_export(False)])
        self.assertEqual(browser_model.observation_findings(conditions, candidate), [])
        steps[2].insert(1, steps[1].pop(1))
        self.assertEqual(browser_model.observation_findings(conditions, candidate), [1])
        steps[1].pop()
        self.assertEqual(browser_model.observation_findings(conditions, candidate), [1, 2])

    def test_exception_setup_uses_the_unique_approved_path_to_the_required_state(self):
        normal = {'kind': 'normal', 'expected': 'Initially Waiting → after clicking Queue, Ready'}
        scenario = {'kind': 'exception', 'steps': ['When Ready is displayed', 'Click Queue'],
                    'expected': '"Already queued" is displayed and Ready remains visible.'}
        setup = browser_obligations.approved_state_setup
        self.assertIsNone(setup(scenario, []))
        self.assertIsNone(setup(scenario, [normal, {**normal, 'expected': 'Initially Waiting → after clicking Skip, Ready'}]))
        self.assertEqual(setup(scenario, [normal]), ('Ready', [{'op': 'click', 'name': 'Queue'}]))
        checks = browser_obligations.state_setup_observations(scenario, 'Ready', 'Queue')
        self.assertEqual([item['target_text'] for item in checks], ['Already queued', 'Ready'])
        self.assertEqual([item['source_step'] for item in checks], [2, 2])
        public = {'kind': 'permission', 'steps': ['Click Queue without signing in'], 'expected': 'The display changes to Ready.'}
        outcome = browser_obligations.public_transition_outcome
        self.assertEqual(outcome(public, [{'op':'click','name':'Queue'}], [normal])['target_text'], 'Ready')
        self.assertIsNone(outcome(public, [{'op':'click','name':'Skip'}], [normal]))

    def test_public_data_case_requires_bound_transport_and_counts_missing_request_as_defect(self):
        plan=copy.deepcopy(PLAN)
        transport={'method':'GET','path':'/public/status','query':{'location':'ID'},'requirement_ids':['REQ-001']}
        with self.assertRaisesRegex(ValueError,'observed browser request'):
            verification_plan.validate(plan,document(),IMPLEMENTATION,public_data=transport,require_public_data=True)
        case=plan['cases'][0]
        fixture={'op':'public_data_fixture','fixture':1,'query':{'location':'harbor'},
                 'status':200,'body':'{"ready":true}','hold':True}
        lookup=[fixture,case['steps'][3],{'op':'public_data_observe','fixture':1},
                {'op':'public_data_release','fixture':1}]
        case['steps'].extend([*lookup,case['steps'][-1]])
        with self.assertRaisesRegex(ValueError,'fixed GET transport'):
            verification_plan.validate(plan,document(),IMPLEMENTATION)
        self.assertEqual(verification_plan.validate(plan,document(),IMPLEMENTATION,public_data=transport,
                                                   require_public_data=True),plan)
        proof=observations(plan)
        rows=proof['cases'][0]['responses']
        for index in (-5,-3,-2):
            rows[index].update(count=None,box=None)
        rows[-3]['actual']={'matched':False,'requests':['http://127.0.0.1:8080/public/statu']}
        rows[-2]['error']='Held public data request was not observed'
        result=verification_plan.evaluate(plan,proof)[0]
        self.assertFalse(result['passed'])
        self.assertEqual(result['mismatch_steps'],[len(rows)-2])
        missing_release=copy.deepcopy(plan)
        missing_release['cases'][0]['steps'].pop(-2)
        with self.assertRaisesRegex(ValueError,'held response released'):
            verification_plan.validate(missing_release,document(),IMPLEMENTATION,public_data=transport)
        with self.assertRaisesRegex(ValueError,'screen after observing'):
            browser_plan.validate_public_data(lookup,transport,require_screen=True)
        self.assertTrue(browser_plan.validate_public_data(lookup,transport))
        with self.assertRaisesRegex(ValueError,'after registering'):
            browser_plan.validate_public_data([lookup[0],*lookup[2:],case['steps'][-1]],transport,require_screen=True)

    def test_storage_readback_requires_an_approved_unique_query_control(self):
        description = 'A search field labelled Search records. Searching returns only records that contain the query text.'
        procedures = ['Enter Alpha in Search records. Verify that the matching record is visible.']
        control = {'role': 'searchbox', 'label': 'Search records:'}
        self.assertEqual(browser_obligations.storage_query_target(description, procedures, {'controls': [control]}),
                         {'by': 'label', 'value': 'Search records:'})
        self.assertIsNone(browser_obligations.storage_query_target(description, procedures, {'controls': [control, control]}))
        self.assertIsNone(browser_obligations.storage_query_target(description, [], {'controls': [control]}))
        self.assertIsNone(browser_obligations.storage_query_target('A search field labelled Search records.',
                                                                  procedures, {'controls': [control]}))

    def test_storage_readback_uses_scoped_approved_value_and_avoids_duplicate_probe(self):
        query = {'by': 'label', 'value': 'Search records:'}
        scope = {'by': 'role', 'value': 'table'}
        check = {'op': 'expect', 'target': {'by': 'text', 'value': 'Draft note'},
                 'property': 'count', 'value': 0, 'within': scope}
        case = {'steps': [{'op': 'block_storage_writes'},
                          {'op': 'fill', 'target': {'by': 'label', 'value': 'Note'}, 'value': 'Draft note'},
                          {'op': 'click', 'target': {'by': 'role', 'value': 'button', 'name': 'Create'}},
                          check],
                'coverage': [{'source_step': 1, 'step_indices': [1, 2, 3, 4], 'rationale': 'Reject an unsaved note'}]}
        conditions = [{'negative_observation': {'target_text': 'Draft note', 'property': 'count',
                                                'value': 0, 'source_step': 1, 'observed_scope': scope}}]
        for _ in range(2):
            browser_obligations.storage_readback(case, conditions, query)
        self.assertEqual(case['steps'][4:], [{'op': 'fill', 'target': query, 'value': 'Draft note'}, check])
        self.assertEqual(case['coverage'][0]['step_indices'], list(range(1, 7)))

    def test_storage_operations_require_capability_and_bounded_actions(self):
        plan=browser_storage_fixture.plan()
        approved=browser_storage_fixture.document()
        implementation=browser_storage_fixture.STORAGE_IMPLEMENTATION
        self.assertEqual(verification_plan.validate(plan,approved,implementation),plan)
        with self.assertRaisesRegex(ValueError,'localStorage generation'):
            verification_plan.validate(plan,approved,IMPLEMENTATION)
        broken=copy.deepcopy(plan)
        broken['cases'][2]['steps'][4]=copy.deepcopy(broken['cases'][2]['steps'][5])
        with self.assertRaisesRegex(ValueError,'followed by reload'):
            verification_plan.validate(broken,approved,implementation)
        broken=copy.deepcopy(plan)
        broken['cases'][0]['steps'][10]['url']='http://127.0.0.1:8080/other'
        with self.assertRaises(ValueError):
            verification_plan.validate(broken,approved,implementation)

    def test_empty_and_multiple_sets_are_complete_count_observations(self):
        plan=copy.deepcopy(PLAN)
        plan['cases'][0]['steps'][0].update(property='count',value=1)
        for count in (0,2):
            with self.subTest(count=count):
                proof=observations(plan)
                proof['cases'][0]['responses'][0].update(actual=count,count=count,box=None,error='Observation timeout: count')
                result=verification_plan.evaluate(plan,proof)[0]
                self.assertFalse(result['passed'])
                self.assertEqual(result['incomplete_steps'],[])

    def test_absent_exact_text_is_a_mismatch_only_after_a_readable_observation(self):
        plan = copy.deepcopy(PLAN)
        plan['cases'][0]['steps'] = [
            {'op': 'click', 'target': {'by': 'role', 'value': 'button', 'name': 'Apply'}},
            {'op': 'expect', 'target': {'by': 'text', 'value': 'Changes required'},
             'property': 'visible', 'value': True},
        ]
        for context in ('missing', 'present', 'failed_action', 'missing_scope', 'ambiguous', 'wrong_target_type',
                        'navigation_error'):
            with self.subTest(context=context):
                candidate = copy.deepcopy(plan)
                proof = observations(candidate)
                case = proof['cases'][0]
                action, result = case['responses']
                if context != 'present':
                    result.update(actual=False, count=0, box=None, error='Observation timeout: visible')
                if context == 'failed_action':
                    action.update(count=0, box=None, error='Action failed')
                elif context == 'missing_scope':
                    result.update(actual=None, error='Observation scope must resolve to exactly one region')
                elif context == 'ambiguous':
                    result.update(actual=None, count=2)
                elif context == 'wrong_target_type':
                    candidate['cases'][0]['steps'][1]['target'] = {'by': 'label', 'value': 'Unknown label'}
                elif context == 'navigation_error':
                    case['console_errors'] = ['Application page did not load']
                finding = verification_plan.evaluate(candidate, proof)[0]
                self.assertEqual(finding['passed'], context == 'present')
                self.assertEqual(finding['mismatch_steps'], [2] if context == 'missing' else [])
                if context not in ('missing', 'present'):
                    self.assertIn(2, finding['incomplete_steps'])

    def test_explicit_storage_preparation_cannot_be_replaced_with_a_request_or_shifted(self):
        plan = browser_storage_fixture.plan()
        approved = browser_storage_fixture.document()
        implementation = browser_storage_fixture.STORAGE_IMPLEMENTATION
        setup = plan['cases'][3]['steps']
        replacement = {'op': 'http', 'request': {'method': 'POST', 'path': '/setup', 'headers': {},
                       'body': None, 'expected': {'status': 200, 'content_type': 'application/json',
                                                  'format': 'json', 'body': {}}}}
        for first, second in ((replacement, setup[4]), (setup[4], setup[3])):
            broken = copy.deepcopy(plan)
            broken['cases'][3]['steps'][3:5] = [first, second]
            with self.assertRaisesRegex(ValueError, 'must start with browser setup block_storage_writes'):
                verification_plan.validate(broken, approved, implementation)

    def test_property_error_and_missing_value_cannot_be_evidence_of_an_app_defect(self):
        for error in ('Node is not an input element',''):
            proof=observations()
            proof['cases'][0]['responses'][1].update(actual=None,error=error)
            result=verification_plan.evaluate(PLAN,proof)[0]
            self.assertFalse(result['passed'])
            self.assertEqual(result['incomplete_steps'],[2])

    def test_real_value_mismatch_is_complete_but_an_unreadable_target_is_not(self):
        for update,expected in (({'actual':'999','error':'Observation timeout: text'},[]),
                ({'actual':None,'count':2,'error':'Observation timeout: text'},[1]),
                ({'actual':'0','error':'Execution context was destroyed'},[1]),
                ({'actual':'0','box':None},[1])):
            proof=observations();proof['cases'][0]['responses'][0].update(update)
            result=verification_plan.evaluate(PLAN,proof)[0]
            self.assertFalse(result['passed'])
            self.assertEqual(result['incomplete_steps'],expected)

    def test_literal_text_is_authored_once_and_expanded_identically_for_review_and_execution(self):
        case=PLAN['cases'][0];raw=proposal(case);scenario=verification_plan.scenarios(document())[case['id']]
        literal={'op':'expect','target':{'by':'text','value':'Ready'},'property':'text'}
        raw['procedures'][0]['steps'][0]=literal
        compiled=browser_model.compile_case(raw,case['id'],scenario)
        self.assertEqual(compiled['steps'][0],{**literal,'value':'Ready'})
        reviewed=browser_model.review_case(raw)['procedures'][0]['steps'][0]
        self.assertEqual({k:v for k,v in reviewed.items() if k!='step_index'},compiled['steps'][0])
        self.assertNotIn('value',literal)
        wrong=copy.deepcopy(raw);wrong['procedures'][0]['steps'][0]['value']='Different'
        explicit=browser_model.compile_case(wrong,case['id'],scenario)
        self.assertEqual(explicit['steps'][0]['value'],'Different')
        bad_plan=copy.deepcopy(PLAN);bad_plan['cases'][0]=explicit
        with self.assertRaisesRegex(ValueError,'Exact text'):browser_plan.validate(bad_plan,document())
        missing=copy.deepcopy(raw);missing['procedures'][0]['steps'][0]['target']['by']='label'
        with self.assertRaises(ValueError):browser_model.compile_case(missing,case['id'],scenario)


    def test_retry_receives_all_review_findings_after_long_reasons_and_interval_failure(self):
        case=PLAN['cases'][0]
        rejected=review(case,'missing','A'*2000)
        rejected['expected_conditions'][0].update(status='covered',scope='throughout')
        answers=[model_proposal(case),rejected]
        for accepted in PLAN['cases']:
            answers.extend([model_proposal(accepted),review(accepted)])
        with patch.object(code_model,'request_json',side_effect=answers) as client:
            self.assertEqual(browser_model.generate(document()),PLAN)
        findings=client.call_args_list[2].args[1]['previous_proposal']['findings']
        self.assertEqual([r['source_step'] for r in findings if 'source_step' in r],
                         [b['source_step'] for b in rejected['procedures']])
        conditions=[r for r in findings if 'condition_index' in r]
        self.assertEqual([r['condition_index'] for r in conditions],
                         [r['condition_index'] for r in rejected['expected_conditions']])
        self.assertIn('intervals',conditions[0]['reason'])
        self.assertLessEqual(sum(len(r['reason']) for r in findings),4000)

    def test_throughout_observation_requires_initial_and_every_action_interval(self):
        observed={'op':'expect','target':{'by':'role','value':'button','name':'Continue'},'property':'enabled','value':True}
        action={'op':'click','target':observed['target']}
        source={'procedures':[{'source_step':1,'steps':[copy.deepcopy(observed),action,copy.deepcopy(observed)]},
                              {'source_step':2,'steps':[action,copy.deepcopy(observed)]}]}
        condition={'condition_index':1,'observations':[{'source_step':1,'step_index':1}]}
        browser_model.validate_throughout(condition,source)
        source['procedures'][0]['steps'][2]['target']['bind']=None
        browser_model.validate_throughout(condition,source)
        for block,index in ((0,0),(0,2),(1,1)):
            missing=copy.deepcopy(source);missing['procedures'][block]['steps'][index]['value']=False
            with self.assertRaisesRegex(ValueError,'intervals'):browser_model.validate_throughout(condition,missing)
        condition['observations']=[{'source_step':1,'step_index':2}]
        with self.assertRaises(ValueError):browser_model.validate_throughout(condition,source)

    def test_initial_button_schema_uses_interface_facts_and_rejects_unknown_binding(self):
        context={'controls':[{'role':'button','aria_label':'','label':'','visible_text':name} for name in ('Add','Reset')]}
        wrong=model_proposal(PLAN['cases'][0]);wrong['procedures'][1]['steps'][1]['target'].update(name='Not initially present',bind='initial')
        answers=[wrong]
        for case in PLAN['cases']:answers += [model_proposal(case),review(case)]
        with patch.object(code_model,'request_json',side_effect=answers) as client:
            self.assertEqual(browser_model.generate(document(),ui_interface=context),PLAN)
        buttons=client.call_args_list[0].kwargs['schema']['$defs']['ButtonTarget']['anyOf']
        initial=next(b for b in buttons if b['properties']['bind'].get('const')=='initial')
        self.assertEqual(initial['properties']['name']['enum'],['Add','Reset'])
        self.assertIn('not in the executed initial interface',client.call_args_list[1].args[1]['previous_proposal']['error'])

    def test_static_screen_plan_requires_browser_actions_and_observations(self):
        proposal_with_http = model_proposal(PLAN['cases'][0])
        request = {'op':'http','request':{'method':'GET','path':'/','headers':{},'body':None,
                   'expected':{'status':200,'content_type':'text/html','format':'text','body':'Value 0'}}}
        proposal_with_http['procedures'][0]['steps'].insert(0,request)
        answers = [proposal_with_http]
        for case in PLAN['cases']:
            answers.extend([model_proposal(case),review(case)])
        with patch.object(code_model,'request_json',side_effect=answers) as client:
            self.assertEqual(verification_model.generate(document(),interface='browser-static'),PLAN)
        schema = client.call_args_list[0].kwargs['schema']
        first_procedure = schema['anyOf'][0]['properties']['procedures']['prefixItems'][0]['properties']
        self.assertNotIn('http',first_procedure['steps']['items']['discriminator']['mapping'])
        self.assertEqual(first_procedure['observation'],{'$ref':'#/$defs/Expect'})
        self.assertIn('Static screen verification',client.call_args_list[1].args[1]['previous_proposal']['error'])

    def test_version6_exact_text_consistency_preserves_label_identity_and_legacy(self):
        plan=copy.deepcopy(PLAN);step=plan['cases'][0]['steps'][0]
        step.update(target={'by':'text','value':'Before'},value='After')
        with self.assertRaisesRegex(ValueError,'Exact text'):browser_plan.validate(plan,document())
        plan['schema_version']=5
        self.assertEqual(browser_plan.validate(plan,document()),plan)
        plan['schema_version']=6;step['target']={'by':'label','value':'Stable output name'}
        self.assertEqual(browser_plan.validate(plan,document()),plan)
        step.update(target={'by':'text','value':' Ready '},value='Ready')
        self.assertEqual(browser_plan.validate(plan,document()),plan)

    def test_recovered_first_scenario_review_continues_to_remaining_scenarios(self):
        first=PLAN['cases'][0]
        answers=[model_proposal(first),review(first,'missing','Synthetic missing condition'),model_proposal(first),review(first)]
        for case in PLAN['cases'][1:]:answers += [model_proposal(case),review(case)]
        with patch.object(code_model,'request_json',side_effect=answers) as client:
            self.assertEqual(browser_model.generate(document()),PLAN)
        self.assertEqual(len(client.call_args_list),8)
        self.assertIsNotNone(client.call_args_list[2].args[1]['previous_proposal'])
        self.assertIsNone(client.call_args_list[4].args[1]['previous_proposal'])

    def test_expected_review_preserves_all_approved_text_and_observation_references(self):
        case=PLAN['cases'][0];source=proposal(case)
        scenario=verification_plan.scenarios(document())[case['id']]
        valid=review(case)
        parts=browser_model.expected_conditions(scenario)
        self.assertEqual(' '.join(row['approved_text'] for row in parts),scenario['expected'])
        browser_model.validate_review(valid,source,scenario)
        for change in (lambda r:r['expected_conditions'].pop(),
                       lambda r:r['expected_conditions'].reverse(),
                       lambda r:r['expected_conditions'][0].update(condition_index=999),
                       lambda r:r['expected_conditions'][0].update(observations=[]),
                       lambda r:r['expected_conditions'][0].update(observations=[{'source_step':2,'step_index':1}]),
                       lambda r:r['expected_conditions'][0].update(observations=[{'source_step':999,'step_index':1}]),
                       lambda r:r['expected_conditions'][0].update(status='missing')):
            bad=copy.deepcopy(valid);change(bad)
            with self.assertRaises(ValueError):browser_model.validate_review(bad,source,scenario)

    def test_structured_review_requires_every_procedure_and_real_assertion_references(self):
        case=PLAN['cases'][0];source=proposal(case)
        browser_model.validate_review(review(case),source,verification_plan.scenarios(document())[case['id']])
        for mutate in (lambda r:r['procedures'].pop(),
                       lambda r:r['procedures'][0].update(checked_steps=[]),
                       lambda r:r['procedures'][0].update(checked_steps=[999]),
                       lambda r:r['procedures'][1].update(checked_steps=[1]),
                       lambda r:r['procedures'][0].update(status='missing',reason='No problem'),
                       lambda r:r['procedures'][0].update(status='contradictory')):
            bad=review(case);mutate(bad)
            with self.assertRaises(ValueError):browser_model.validate_review(bad,source,verification_plan.scenarios(document())[case['id']])

    def test_interface_snapshot_is_version_bound_and_not_an_expected_result(self):
        snapshot={'schema_version':1,'generation_id':'generation','files_sha256':{'app.py':'sha'},
            'controls':[{'role':'textbox','tag':'input','input_type':'text','aria_label':'','label':'Entry:','visible_text':''}],
            'named_regions':[{'tag':'output','aria_label':'Result','declared_role':''}],
            'errors':['private diagnostic: observed output'],'truncated':False}
        bound=browser_interface.validate(snapshot,{'id':'generation','files_sha256':{'app.py':'sha'}})
        context=browser_interface.model_context(bound)
        self.assertNotIn('errors',context)
        self.assertNotIn('files_sha256',context)
        for wrong in ({'id':'other','files_sha256':{'app.py':'sha'}},{'id':'generation','files_sha256':{'app.py':'changed'}}):
            with self.assertRaises(ValueError):browser_interface.validate(snapshot,wrong)
        invalid=copy.deepcopy(snapshot);invalid['controls'][0]['value']='must not cross boundary'
        with self.assertRaises(ValueError):browser_interface.validate(invalid,{'id':'generation','files_sha256':{'app.py':'sha'}})
        answers=[]
        for case in PLAN['cases']:answers += [model_proposal(case),review(case)]
        with patch.object(code_model,'request_json',side_effect=answers) as client:
            self.assertEqual(browser_model.generate(document(),ui_interface=context),PLAN)
        for call in client.call_args_list:
            self.assertEqual(call.args[1]['approved_procedures'],[{'source_step':i,'approved_text':text}
                for i,text in enumerate(call.args[1]['scenario']['steps'],1)])
            self.assertEqual(call.args[1]['ui_interface'],context)
            self.assertEqual(call.args[1]['document']['content']['requirements'][0]['scenarios'],
                [{k:v for k,v in call.args[1]['scenario'].items() if k!='requirement_id'}])
            self.assertNotIn('files',call.args[1])

    def test_standard_role_schema_and_name_prohibited_roles(self):
        browser_plan.RoleTarget(by='role',value='searchbox',name='Search')
        browser_plan.UnnamedTarget(by='role',value='paragraph')
        browser_plan.TextTarget(by='label',value='Notice area')
        browser_plan.CheckableTarget(by='role',value='radio',checked=True)
        with self.assertRaises(ValueError):browser_plan.RoleTarget(by='role',value='button',checked=True)
        with self.assertRaises(ValueError):browser_plan.ButtonTarget(by='role',value='button')
        with self.assertRaises(ValueError):browser_plan.Expect(op='expect',target={'by':'role','value':'button','name':'Action'},property='checked',value=True)
        with self.assertRaises(ValueError):browser_plan.Fill(op='fill',target={'by':'role','value':'button','name':'Action'},value='text')
        with self.assertRaises(ValueError):browser_plan.RoleTarget(by='role',value='paragraph',name='Notice area')
        with self.assertRaises(ValueError):browser_plan.UnnamedTarget(by='role',value='paragraph',name='Notice area')
        schema=browser_plan.Case.model_json_schema()
        self.assertIn('searchbox',schema['$defs']['RoleTarget']['properties']['value']['enum'])
        self.assertNotIn('name',schema['$defs']['UnnamedTarget']['properties'])

    def test_initial_binding_is_explicit_button_only_and_versioned(self):
        plan=copy.deepcopy(PLAN)
        plan['cases'][0]['steps'][3]['target']['bind']='initial'
        self.assertEqual(browser_plan.validate(plan,document()),plan)
        plan['schema_version']=5
        with self.assertRaisesRegex(ValueError,'version 6'):browser_plan.validate(plan,document())
        old=copy.deepcopy(PLAN);old['schema_version']=5
        self.assertEqual(verification_plan.validate(old,document(),IMPLEMENTATION),old)
        for target in ({'by':'role','value':'textbox','bind':'initial'},
                       {'by':'role','value':'checkbox','bind':'initial'},
                       {'by':'text','value':'Heading','bind':'initial'}):
            with self.assertRaises(ValueError):browser_plan.Expect(op='expect',target=target,property='text',value='text')

    def test_interface_and_coverage_are_bound_to_every_approved_step(self):
        self.assertEqual(verification_plan.validate(PLAN,document(),IMPLEMENTATION),PLAN)
        for change in (lambda p:p['cases'].pop(), lambda p:p['cases'][0]['coverage'].pop(),
                       lambda p:p['cases'][0]['coverage'][0].update(step_indices=[99]),
                       lambda p:p['cases'][0]['coverage'][0].update(step_indices=[3])):
            bad=copy.deepcopy(PLAN);change(bad)
            with self.assertRaises(ValueError):verification_plan.validate(bad,document(),IMPLEMENTATION)
        with self.assertRaises(ValueError):verification_plan.validate(PLAN,document(),{'runtime':'python-3.12-stdlib','reason':'API'})
        with self.assertRaises(ValueError):verification_plan.validate({'schema_version':1,'cases':[]},document(),IMPLEMENTATION)

    def test_no_arbitrary_programs_urls_selectors_or_weak_expected_types(self):
        for step in ({'op':'evaluate','code':'return true'}, {'op':'goto','url':'https://example.com'},
                     {'op':'click','target':{'by':'css','value':'*'}},
                     {'op':'expect','target':{'by':'role','value':'button'},'property':'count','value':True},
                     {'op':'expect','target':{'by':'role','value':'heading'},'property':'text','value':1}):
            bad=copy.deepcopy(PLAN);bad['cases'][0]['steps'][0]=step
            with self.assertRaises(ValueError):verification_plan.validate(bad,document())

    def test_public_permissions_and_restricted_direct_api_denial(self):
        public=document();public['content']['requirements'][0]['scenarios'][2]['expected']='Public screen can display the number 401 without credentials'
        verification_plan.validate(PLAN,public)
        doc=document();doc['content']['requirements'][0]['scenarios'][2]['expected']='HTTP 403 forbidden for anonymous callers'
        with self.assertRaises(ValueError):verification_plan.validate(PLAN,doc)
        plan=copy.deepcopy(PLAN);case=plan['cases'][2];case['access']='restricted'
        with self.assertRaises(ValueError):verification_plan.validate(plan,doc)
        case['steps'].append({'op':'http','request':{'method':'GET','path':'/restricted','headers':{},'body':None,
            'expected':{'status':403,'content_type':'application/json','format':'json','body':{'error':'forbidden'}}}})
        case['coverage'][0]['step_indices'].append(3)
        normalized=verification_plan.validate(plan,doc)
        self.assertEqual(verification_plan.validate(normalized,doc),normalized)
        self.assertIn('body',normalized['cases'][2]['steps'][-1]['request'])
        self.assertIsNone(normalized['cases'][2]['steps'][-1]['request']['body'])
        case['steps'][-1]['request']['path']='http://other.example/'
        with self.assertRaises(ValueError):verification_plan.validate(plan,doc)

    def test_server_recomputes_values_console_failures_missing_actions_and_screenshot_hash(self):
        self.assertTrue(all(r['passed'] for r in verification_plan.evaluate(PLAN,observations())))
        bad=observations();bad['cases'][0]['responses'][4]['actual']='999'
        self.assertFalse(verification_plan.evaluate(PLAN,bad)[0]['passed'])
        bad=observations();bad['cases'][0]['console_errors']=['Uncaught TypeError']
        self.assertFalse(verification_plan.evaluate(PLAN,bad)[0]['passed'])
        bad=observations();bad['cases'][0]['responses'][0]['box']=None
        self.assertFalse(verification_plan.evaluate(PLAN,bad)[0]['passed'])
        empty=observations();empty['cases'][1]['responses'][-1]['box']=None
        self.assertTrue(verification_plan.evaluate(PLAN,empty)[1]['passed'])
        bad=observations();bad['cases'][0]['responses'][0]['error']='Observation timeout'
        self.assertFalse(verification_plan.evaluate(PLAN,bad)[0]['passed'])
        for change in (lambda p:p['cases'][0]['responses'].pop(),
                       lambda p:p['cases'][0]['responses'][0].update(passed=True),
                       lambda p:p['cases'][0]['screenshot'].update(sha256='old')):
            bad=observations();change(bad)
            with self.assertRaises(ValueError):verification_plan.evaluate(PLAN,bad)

    def test_generated_case_and_review_use_approval_only_and_keep_feedback(self):
        answers=[]
        for case in PLAN['cases']:answers += [model_proposal(case),review(case)]
        with patch.object(code_model,'request_json',side_effect=answers) as client:
            self.assertEqual(browser_model.generate(document()),PLAN)
        for call in client.call_args_list:
            self.assertEqual(call.args[1]['document']['content']['requirements'][0]['scenarios'],
                [{k:v for k,v in call.args[1]['scenario'].items() if k!='requirement_id'}])
            self.assertNotIn('files',call.args[1]);self.assertNotIn('implementation',call.args[1])
        reviewed=client.call_args_list[1].args[1]['case']['procedures']
        self.assertEqual([{k:v for k,v in s.items() if k!='step_index'} for block in reviewed for s in block['steps']],PLAN['cases'][0]['steps'])
        for block in reviewed:self.assertEqual([s['step_index'] for s in block['steps']],list(range(1,len(block['steps'])+1)))
        self.assertNotIn('observations',reviewed[0])
        ordinary=client.call_args_list[0].kwargs['schema']
        restricted=client.call_args_list[4].kwargs['schema']
        block=ordinary['anyOf'][0]['properties']['procedures']['prefixItems'][0]
        self.assertIn('observation',block['required'])
        self.assertEqual(block['properties']['observation']['anyOf'],[{'$ref':'#/$defs/Expect'},{'$ref':'#/$defs/Http'}])
        self.assertEqual(block['properties']['steps']['maxItems'],39)
        self.assertNotIn('access',ordinary['anyOf'][0]['properties'])
        self.assertIn('access',restricted['anyOf'][0]['required'])
        self.assertEqual(restricted['anyOf'][0]['properties']['access']['enum'],['public','restricted'])
        checked=next(s for s in ordinary['$defs']['Expect']['anyOf'] if s['properties']['property'].get('enum')==['checked'])
        self.assertEqual(checked['properties']['value']['type'],'boolean')
        self.assertEqual(checked['properties']['target'],{'$ref':'#/$defs/CheckableTarget'})
        literal=next(s for s in ordinary['$defs']['Expect']['anyOf'] if s['properties']['target'].get('properties',{}).get('by',{}).get('const')=='text')
        self.assertNotIn('value',literal['properties']);self.assertNotIn('value',literal['required'])
        rejected=[model_proposal(PLAN['cases'][0]),review(PLAN['cases'][0],'missing','The approved reset state is not covered')]*2
        with patch.object(code_model,'request_json',side_effect=rejected) as client:
            with self.assertRaises(model.ModelError):browser_model.generate(document())
            self.assertIsNotNone(client.call_args_list[2].args[1]['previous_proposal'])
        with patch.object(code_model,'request_json',return_value={'error':'Unsupported device input'}):
            with self.assertRaises(model.ModelError):browser_model.generate(document())

    def test_action_only_proposal_is_retried_without_invoking_content_review(self):
        missing = model_proposal(PLAN['cases'][0])
        missing['procedures'][1].pop('observation')
        action = copy.deepcopy(missing)
        action['procedures'][1]['observation'] = action['procedures'][1]['steps'][-1]
        with patch.object(code_model, 'request_json', side_effect=[missing, action]) as client:
            with self.assertRaisesRegex(model.ModelError, 'invalid_browser_plan: Procedure 2 needs an observation'):
                browser_model.generate(document())
        self.assertEqual(client.call_count, 2)
        self.assertEqual(client.call_args.args[1]['previous_proposal']['case'], missing)

    def test_truncated_browser_response_retries_with_same_approval_and_schema(self):
        answers = [answer for case in PLAN['cases'] for answer in (model_proposal(case), review(case))]
        for stage, index in (('proposal', 0), ('review', 1)):
            with self.subTest(stage=stage):
                events = []
                replies = [*answers[:index], model.ModelError('response_truncated'), *answers]
                with patch.object(code_model, 'request_json', side_effect=replies) as client:
                    self.assertEqual(browser_model.generate(document(), audit=events.append), PLAN)
                failure, retry = client.call_args_list[index:index+2]
                self.assertEqual(retry.args[1]['document'], failure.args[1]['document'])
                self.assertEqual(retry.kwargs['schema'], client.call_args_list[0].kwargs['schema'])
                self.assertIn('response_truncated', retry.args[0])
                self.assertEqual(events[index]['stage'], stage+'_error')
                self.assertEqual(events[index]['payload'], {'error':'response_truncated'})
        for errors in (['response_truncated','response_truncated'], ['unavailable']):
            with self.subTest(errors=errors), patch.object(code_model, 'request_json',
                    side_effect=[model.ModelError(error) for error in errors]) as client:
                with self.assertRaisesRegex(model.ModelError, '^'+errors[-1]+'$'):
                    browser_model.generate(document())
                self.assertEqual(client.call_count, len(errors))

    def test_oversized_browser_proposal_retries_without_echoing_its_operations(self):
        answers = [answer for case in PLAN['cases'] for answer in (model_proposal(case), review(case))]
        for index in (0, 2):
            with self.subTest(case=answers[index]['id']):
                oversized = copy.deepcopy(answers[index])
                for block in oversized['procedures'][:2]:
                    block['steps'] = [{'op':'reload'}] * 39
                replies = [*answers[:index], oversized, *answers[index:]]
                with patch.object(code_model, 'request_json', side_effect=replies) as client:
                    self.assertEqual(browser_model.generate(document()), PLAN)
                initial, retry, assessment = client.call_args_list[index:index+3]
                feedback = retry.args[1]['previous_proposal']
                self.assertEqual(set(feedback), {'error', 'procedure_counts'})
                self.assertEqual(feedback['procedure_counts'][:2],
                                 [{'source_step':1,'count':40},{'source_step':2,'count':40}])
                self.assertEqual(retry.args[1]['approved_procedures'], initial.args[1]['approved_procedures'])
                self.assertEqual(retry.kwargs['schema'], initial.kwargs['schema'])
                self.assertIn(browser_model.OVERSIZED_PROPOSAL, retry.args[0])
                self.assertNotIn(browser_model.OVERSIZED_PROPOSAL, assessment.args[0])

        oversized = copy.deepcopy(answers[0])
        for block in oversized['procedures'][:2]:
            block['steps'] = [{'op':'reload'}] * 39
        with patch.object(code_model, 'request_json', side_effect=[oversized, oversized]) as client:
            with self.assertRaisesRegex(model.ModelError, 'invalid_browser_plan: .*case maximum is 40'):
                browser_model.generate(document())
        self.assertEqual(client.call_count, 2)

    def test_static_screen_schema_offers_reload_only_with_an_approved_reload_condition(self):
        for expected in ('', ' Refreshing the page restores the initial value.',
                         ' 새로고침하면 초기값으로 돌아갑니다.'):
            with self.subTest(expected=expected):
                approved = document()
                approved['content']['requirements'][0]['scenarios'][0]['expected'] += expected
                with patch.object(code_model, 'request_json', side_effect=model.ModelError('unavailable')) as client:
                    with self.assertRaisesRegex(model.ModelError, 'unavailable'):
                        browser_model.generate(approved, interface='browser-static')
                mapping = client.call_args_list[0].kwargs['schema']['anyOf'][0]['properties'][
                    'procedures']['prefixItems'][0]['properties']['steps']['items']['discriminator']['mapping']
                self.assertEqual('reload' in mapping, bool(expected))

        unapproved = model_proposal(PLAN['cases'][0])
        unapproved['procedures'][0]['steps'].insert(0, {'op':'reload'})
        with patch.object(code_model, 'request_json', side_effect=[unapproved, unapproved]):
            with self.assertRaisesRegex(model.ModelError, 'Use reload only for an approved'):
                browser_model.generate(document(), interface='browser-static')

    def test_public_data_plan_retries_a_proposal_without_request_observation(self):
        proposal=model_proposal(PLAN['cases'][0])
        transport={'method':'GET','path':'/public/tides','query':{'port':'code'},'requirement_ids':['REQ-001']}
        with patch.object(code_model,'request_json',side_effect=[proposal,proposal]) as client:
            with self.assertRaisesRegex(model.ModelError,'required_public_data'):
                browser_model.generate(document(),public_data=transport)
        self.assertEqual(client.call_count,2)

        payload=client.call_args.args[1]
        self.assertEqual(payload['public_data_transport'],transport)
        self.assertIn('required_public_data',payload['previous_proposal']['error'])
        fixture={'source_step':2,'query':{'port':'west'},'status':200,'body':'{"height":731}',
                 'screen_text':['731','Harbor Authority']}
        lookup=copy.deepcopy(proposal)
        lookup['procedures'][1]['observation']=None
        bound=browser_model.bind_required_public_data({**lookup,'required_public_data':fixture})
        operations=browser_model.expand_observations(bound)['procedures'][1]['steps']
        self.assertEqual(operations[0]['op'],'public_data_fixture')
        self.assertEqual(operations[-3],{'op':'public_data_observe','fixture':20})
        self.assertEqual(operations[-2:], [
            {'op':'expect','target':{'by':'text_fragment','value':value},'property':'visible','value':True}
            for value in fixture['screen_text']])
        for step in operations[-2:]:
            browser_plan.Expect.model_validate(step)
        for texts in ([],[' '],['731',' 731 ']):
            with self.subTest(texts=texts), self.assertRaisesRegex(ValueError,'distinct visible texts'):
                browser_model.bind_required_public_data({**lookup,'required_public_data':{**fixture,'screen_text':texts}})

    def test_public_data_schema_filters_operations_in_both_response_branches(self):
        from dev_agent.engines.development.generation import official_docs

        doc = document()
        doc['content']['requirements'][0]['scenarios'] = [{
            'kind':'normal','steps':['Select a region and click Read.', 'Reload the page.'],
            'expected':'The observation and source are visible.'}]
        transport = {'method':'GET','path':official_docs.OBSERVATIONS_PATH,
                     'query':{'country':'code','year':'date','indicator':'code'},'requirement_ids':['REQ-001']}
        with patch.object(code_model,'request_json',return_value={'error':'Inspect schema only'}) as client:
            with self.assertRaisesRegex(model.ModelError, 'unsupported_browser_verification'):
                browser_model.generate(doc,public_data=transport)
        response, local, _ = client.call_args.kwargs['schema']['anyOf']
        self.assertEqual(local['properties']['required_public_data'],{'type':'null'})
        for branch in (response,local):
            first, second = branch['properties']['procedures']['prefixItems']
            for block, may_reload in ((first,False),(second,True)):
                with self.subTest(branch=branch is local,may_reload=may_reload):
                    props = block['properties']
                    allowed = props['steps']['items']['discriminator']['mapping']
                    self.assertNotIn('http',allowed)
                    self.assertEqual('reload' in allowed,may_reload)
                    self.assertNotIn('#/$defs/Http',json.dumps(props['observation']))

    def test_overlapping_public_lookups_check_the_same_result_across_release(self):
        self.assertTrue(browser_obligations.reversed_responses('두 번째 응답을 먼저 도착시킨다'))
        self.assertTrue(browser_obligations.reversed_responses('The newer response arrives first'))
        self.assertFalse(browser_obligations.reversed_responses('응답을 먼저 확인한 뒤 창을 닫는다'))
        self.assertIn('Harbor Authority',browser_obligations.approved_display_phrases('Show Harbor Authority as the source.'))
        for text,kind in [('The second response succeeds, the earlier request fails.','earlier_error'),
                          ('최초 요청을 성공으로 완료한 뒤 다음 응답의 오류를 확인한다.','earlier_success'),
                          ('이전 응답을 보류한다. 다음 응답은 실패한다.',None),
                          ('The first response does not fail.',None)]:
            self.assertEqual(browser_obligations.earlier_response_outcome(text),kind)
        query={'country':'JPN','indicator':'SP.DYN.LE00.IN','year':'2015'}
        latest={'query':query,'sample_value':79.25,'source_text':'World Bank'}
        submit={'op':'click','target':{'by':'text','value':'Lookup'}}
        latest.update(inputs=[],submit=submit)
        block={'source_step':1,'rationale':'Overlap two requests','steps':[],'observation':None}
        for response in ({'sample_value':80},{'error_status':502}):
            earlier={'query':{**query,'year':'2014'},'inputs':[],'submit':submit,**response}
            answer={'procedures':[block],'required_public_data':{'source_step':1,'earlier':earlier,'latest':latest}}
            outcome='earlier_error' if 'error_status' in response else 'earlier_success'
            self.assertEqual(browser_model.public_data_outcome(answer['required_public_data'],True),outcome)
            with self.assertRaisesRegex(ValueError,'source name verbatim'):
                browser_model.bind_required_public_data(answer,True,{1},description='A different source')
            bound=browser_model.bind_required_public_data(answer,True,{1},description='Source: World Bank')
            steps=browser_model.expand_observations(bound)['procedures'][0]['steps']
            self.assertTrue(steps[0]['hold'])
            self.assertEqual(steps[0]['status'],response.get('error_status',200))
            self.assertEqual([step['op'] for step in steps],[
                'public_data_fixture','click','public_data_observe','public_data_fixture','click',
                'public_data_observe','expect','expect','public_data_release','expect','expect'])
            self.assertEqual(steps[6:8],steps[9:])
            self.assertEqual(steps[0]['fixture'],steps[8]['fixture'])
            self.assertNotEqual(steps[0]['fixture'],steps[3]['fixture'])
            self.assertEqual([step['target']['value'] for step in steps[9:]],['79.25','World Bank'])

    def test_observation_sample_is_the_value_asserted_on_screen(self):
        lookup=model_proposal(PLAN['cases'][0])
        query={'country':'JPN','indicator':'SP.DYN.LE00.IN','year':'2015'}
        sample={'source_step':2,'query':query,'sample_value':79.25,'source_text':'World Bank'}
        proposal={**lookup,'required_public_data':sample}
        with self.assertRaisesRegex(ValueError,'Use null as the lookup observation'):
            browser_model.bind_required_public_data(proposal,True,{2})
        lookup['procedures'][1]['observation']=None
        bound=browser_model.bind_required_public_data(proposal,True,{2})
        steps=browser_model.expand_observations(bound)['procedures'][1]['steps']
        self.assertEqual(json.loads(steps[0]['body']),{'observations':[{**query,'value':79.25}]})
        self.assertEqual([step['target']['value'] for step in steps[-2:]],['79.25','World Bank'])
        self.assertEqual(len(steps), len(lookup['procedures'][1]['steps'])+4)
        case={'id':'REQ-001:1','steps':steps[-2:]}
        plan={'schema_version':6,'cases':[case]}
        evidence=observations(plan)
        self.assertTrue(browser_plan.evaluate(plan,evidence)[0]['passed'])
        evidence['cases'][0]['responses'][0].update(actual=False,count=0,box=None,error='Observation timeout: visible')
        result=browser_plan.evaluate(plan,evidence)[0]
        self.assertFalse(result['passed'])
        self.assertEqual(result['mismatch_steps'],[1])
        self.assertEqual(result['incomplete_steps'],[])

    def test_observation_fixtures_encode_empty_and_documented_error_responses(self):
        lookup=model_proposal(PLAN['cases'][0])
        lookup['procedures'][1]['observation']=None
        query={'country':'JPN','indicator':'SP.DYN.LE00.IN','year':'2015'}
        for outcome,status,body,label in (({'sample_value':None},200,{'observations':[]},'No observations'),
                                          ({'error_status':502},502,{'error':'invalid_or_unavailable_upstream'},'Unavailable')):
            fixture={'source_step':2,'query':query,'screen_text':[label],**outcome}
            bound=browser_model.bind_required_public_data({**lookup,'required_public_data':fixture},True,{2})
            steps=browser_model.expand_observations(bound)['procedures'][1]['steps']
            self.assertEqual(steps[0]['status'],status)
            self.assertEqual(json.loads(steps[0]['body']),body)
            self.assertEqual(steps[-2]['op'],'public_data_observe')
            self.assertEqual(steps[-1]['target']['value'],label)
        lookup['procedures'][1]['steps'].append({'op':'reload'})
        with self.assertRaisesRegex(ValueError,'before reloading'):
            browser_model.bind_required_public_data({**lookup,'required_public_data':fixture},True,{2})
        self.assertTrue(browser_obligations.explicitly_empty_lookup(['Submit a query that returns no records']))
        self.assertFalse(browser_obligations.explicitly_empty_lookup(['Reject an empty search field']))
        self.assertFalse(browser_obligations.explicitly_empty_lookup(['Query returns zero as the recorded value']))
        description='항만청 데이터를 조회한다. 오류에는 읽기 실패를 표시한다.'
        self.assertEqual(browser_obligations.public_result_literal('항만청 (Port Authority)','출처가 표시된다',description),'항만청')
        self.assertEqual(browser_obligations.public_result_literal('읽기 실패가 표시된다','읽기 실패가 표시된다',description),'읽기 실패')
        self.assertEqual(browser_obligations.public_result_literal('다시 시도','읽기 실패가 표시된다',description),'다시 시도')
        lookup=model_proposal(PLAN['cases'][0])
        lookup['procedures'][1]['observation']=None
        sentence='읽기 실패가 표시된다'
        lookup['procedures'][1]['steps'].append({'op':'expect','property':'visible','value':True,
                                                'target':{'by':'text','value':sentence}})
        proposal={**lookup,'required_public_data':{**fixture,'screen_text':[sentence]}}
        bound=browser_model.bind_required_public_data(proposal,True,{2},approved_expected=sentence,description=description)
        steps=browser_model.expand_observations(bound)['procedures'][1]['steps']
        self.assertEqual([step['target']['value'] for step in steps[-3::2]],['읽기 실패','읽기 실패'])

    def test_secondary_lookup_is_required_when_review_finds_response_dependency(self):
        transport={'method':'GET','path':'/public/tides','query':{'port':'name'},'requirement_ids':['REQ-001']}
        proposed={case['id']:model_proposal(case) for case in PLAN['cases']}
        attempted=[]

        def respond(prompt,payload,*,schema,verification):
            self.assertTrue(verification)
            case_id=payload['scenario_id']
            if 'case' in payload:
                result=review(next(case for case in PLAN['cases'] if case['id']==case_id))
                for row,block in zip(result['procedures'],payload['case']['procedures']):
                    row['checked_steps']=[step['step_index'] for step in block['steps'] if step['op']=='expect']
                for condition in result['expected_conditions']:
                    condition['observations']=[{'source_step':row['source_step'],'step_index':i}
                                               for row in result['procedures'] for i in row['checked_steps']]
                return {**result,'public_data_outcome':'local' if case_id=='REQ-001:3' else 'scripted'}
            answer=copy.deepcopy(proposed[case_id])
            if case_id=='REQ-001:3' or (case_id=='REQ-001:2' and not payload['previous_proposal']):
                return {**answer,'required_public_data':None}
            source_step,status,body,text=(2,200,'{"height":11}','11') if case_id=='REQ-001:1' else (1,502,'{}','Read failed')
            if payload['previous_proposal']:
                attempted.append(payload['previous_proposal']['error'])
                self.assertEqual(len(schema['anyOf']),2)
                self.assertEqual(schema['anyOf'][0]['properties']['required_public_data']['type'],'object')
            block=answer['procedures'][source_step-1]
            block['observation']=None
            answer['required_public_data']={'source_step':source_step,'query':{'port':'west'},'status':status,
                                            'body':body,'screen_text':[text]}
            return answer

        with patch.object(code_model,'request_json',side_effect=respond):
            plan=browser_model.generate(document(),public_data=transport)
        self.assertEqual(len(attempted),1)
        self.assertIn('approved scenario',attempted[0])
        self.assertEqual([step['status'] for step in plan['cases'][1]['steps']
                          if step['op']=='public_data_fixture'],[502])
        self.assertFalse(any(step['op'].startswith('public_data_') for step in plan['cases'][2]['steps']))

    def test_review_without_references_returns_the_missing_condition_to_the_planner(self):
        first = PLAN['cases'][0]
        rejected = review(first)
        rejected['expected_conditions'][0]['observations'] = []
        replies = [model_proposal(first), rejected]
        for case in PLAN['cases']:
            replies.extend([model_proposal(case), review(case)])
        with patch.object(code_model, 'request_json', side_effect=replies) as client:
            self.assertEqual(browser_model.generate(document()), PLAN)
        retry = client.call_args_list[2].args[1]
        findings = retry['previous_proposal']['findings']
        self.assertEqual([(row['condition_index'], row['status']) for row in findings], [(1, 'missing')])
        self.assertIn('observation', findings[0]['reason'])
        self.assertEqual(retry['approved_expected_conditions'], browser_model.expected_conditions(retry['scenario']))

    def test_explicit_negative_visibility_requires_right_target_and_transition(self):
        card = {'by': 'text', 'value': 'Help panel'}
        action = {'op': 'click', 'target': {'by': 'role', 'value': 'button', 'name': 'Dismiss'}}
        visible = {'op': 'expect', 'target': card, 'property': 'visible', 'value': True}
        scenario = {'kind': 'normal', 'steps': ['Verify Help panel is visible.', 'Click Dismiss. Verify Help panel is hidden.'],
                    'expected': 'After dismissal, Help panel is not visible.'}
        proposal = {'procedures': [{'source_step': 1, 'steps': [visible]},
                                   {'source_step': 2, 'steps': [action, {**visible, 'value': False}]}]}
        review = {'procedures': [{'source_step': i, 'status': 'covered', 'checked_steps': [i], 'reason': 'Observed panel'} for i in (1, 2)],
                  'expected_conditions': [{'condition_index': 1, 'scope': 'specific', 'status': 'covered',
                      'reason': 'Panel dismissed', 'observations': [{'source_step': 2, 'step_index': 2}]}]}
        browser_model.validate_review(review, proposal, scenario)
        for update in ({'value': True}, {'target': {'by': 'text', 'value': 'Other panel'}}, {'property': 'count', 'value': 0}):
            wrong = copy.deepcopy(proposal)
            wrong['procedures'][1]['steps'][1].update(update)
            with self.subTest(update=update), self.assertRaises(browser_model.ReviewFindings):
                browser_model.validate_review(review, wrong, scenario)
        early = copy.deepcopy(review)
        early['expected_conditions'][0]['observations'] = [{'source_step': 1, 'step_index': 1}]
        with self.assertRaises(browser_model.ReviewFindings):
            browser_model.validate_review(early, proposal, scenario)
        missing_anchor = copy.deepcopy(proposal)
        missing_anchor['procedures'][0]['steps'][0]['target'] = {'by': 'text', 'value': 'Other panel'}
        with self.assertRaises(browser_model.ReviewFindings):
            browser_model.validate_review(review, missing_anchor, scenario)

    def test_approved_absence_requires_scoped_count_after_reload(self):
        scenario = {'kind': 'normal', 'steps': ['Reload the page.'],
                    'expected': '새로고침 후 “Expired pass”가 목록에 없다.'}
        finding = browser_model.expected_conditions(scenario)[0]['negative_observation']
        self.assertEqual((finding['property'], finding['value']), ('count', 0))
        self.assertTrue(finding['after_reload'])
        absence = {'op': 'expect', 'target': {'by': 'text', 'value': 'Expired pass'}, 'property': 'count', 'value': 0,
                   'within': {'by': 'role', 'value': 'list', 'name': 'Current passes'}}
        refs = [{'source_step': 1, 'step_index': 2}]
        from dev_agent.engines.qa.verification import browser_obligations
        self.assertTrue(browser_obligations.has_observation(finding, [{'steps': [{'op': 'reload'}, absence]}], refs))
        self.assertFalse(browser_obligations.has_observation(finding, [{'steps': [absence, {'op': 'reload'}]}],
                                                            [{'source_step': 1, 'step_index': 1}]))
        for region in (None, {'by': 'role', 'value': 'dialog'}):
            self.assertFalse(browser_obligations.has_observation(finding, [{'steps': [{'op': 'reload'}, {**absence, 'within': region}]}], refs))
        for approved in ('The list is not visible.', 'After reset, all items are absent.', 'Amber or Green is not present.'):
            self.assertIsNone(browser_obligations.from_approval(approved, ['Observe the named display.']))

    def test_unambiguous_approval_guides_final_observation_in_each_procedure(self):
        doc = document()
        doc['content']['requirements'][0]['scenarios'] = [{'kind': 'normal',
            'steps': ['Verify Current pass is visible.', 'Reload the page.'],
            'expected': 'After reload, Current pass is not in the list.'}]
        with patch.object(code_model, 'request_json', return_value={'error': 'test stops after schema emission'}) as client:
            with self.assertRaises(model.ModelError):
                browser_model.generate(doc)
        blocks = client.call_args.kwargs['schema']['anyOf'][0]['properties']['procedures']['prefixItems']
        before, after = [block['properties']['observation'] for block in blocks]
        self.assertEqual(before['properties']['property']['const'], 'visible')
        self.assertIs(before['properties']['value']['const'], True)
        self.assertEqual(after['properties']['property']['const'], 'count')
        self.assertEqual(after['properties']['value']['const'], 0)
        self.assertEqual(after['properties']['target']['properties']['value']['const'], 'Current pass')
        self.assertIn('within', after['required'])

    def test_empty_list_counts_rows_with_the_approved_row_control(self):
        scenario = {'steps': ['Submit a blank name.'], 'expected': 'The list has no records.'}
        description = 'Each row has buttons labelled Open and Remove.'
        condition = browser_model.expected_conditions(scenario, description)[0]['collection_observation']
        check = {'op': 'expect', 'target': {'by': 'role', 'value': 'listitem'}, 'property': 'count', 'value': 0,
                 'within': {'by': 'role', 'value': 'list'}, 'has': {'by': 'role', 'value': 'button', 'name': 'Open'}}
        for observation, matches in ((check, True), ({**check, 'target': check['within']}, False),
                                     ({**check, 'has': None}, False),
                                     ({**check, 'has': {**check['has'], 'name': 'Unrelated'}}, False)):
            with self.subTest(observation=observation):
                self.assertEqual(browser_model.observation_findings(
                    [{'collection_observation': condition, 'condition_index': 1}],
                    {'procedures': [{'steps': [observation]}]}), [] if matches else [1])
        schema = browser_plan.Expect.model_validate(check).model_dump(exclude_none=True)
        self.assertEqual(schema['has'], check['has'])
        with self.assertRaises(ValueError):
            browser_plan.Expect.model_validate({**check, 'property': 'visible', 'value': True})

    def test_empty_collection_preserves_the_approved_action_and_the_region(self):
        scenario = {'steps': ['Leave Title blank and click Submit.'], 'expected': 'The table is empty.'}
        description = 'The form has a Submit button. Each row has a button labelled Open.'
        conditions = browser_model.expected_conditions(scenario, description)
        region = {'by': 'role', 'value': 'table'}
        button = {'op': 'click', 'target': {'by': 'role', 'value': 'button', 'name': 'Submit'}}
        check = {'op': 'expect', 'target': {'by': 'role', 'value': 'row'}, 'property': 'count', 'value': 0,
                 'within': region, 'has': {'by': 'role', 'value': 'button', 'name': 'Open'}}
        absent = {'op': 'expect', 'target': region, 'property': 'count', 'value': 0}
        for steps, missing in (([button, check], []), ([check], [1]), ([check, button], [1]),
                               ([button, absent, check], [1]), ([absent, button, check], [])):
            self.assertEqual(browser_model.observation_findings(conditions, {'procedures': [{'steps': steps}]}), missing)

    def test_empty_collection_with_message_requires_both_observations(self):
        scenario = {'steps':['Submit the request.'],'expected':'Enter an asset code is visible and the inventory table is empty.'}
        interface = {'region_counts':{'table':1,'grid':0},
                     'named_regions':[{'tag':'table','declared_role':'','aria_label':'Inventory'}]}
        description = 'The form shows "Enter an asset code" when a code is missing.'
        conditions = browser_model.expected_conditions(scenario,description,interface)
        table = {'by':'role','value':'table'}
        row_count = {'op':'expect','target':{'by':'role','value':'row'},'within':table,
                     'has':{'by':'role','value':'cell'},'property':'count','value':0}
        message = {'op':'expect','target':{'by':'text','value':'Enter an asset code'},'property':'visible','value':True}
        layout_count = {'op':'expect','target':table,'property':'count','value':0}
        named_layout = {**layout_count,'target':{**table,'name':'Inventory'}}
        for steps, missing in (([message,row_count],[]), ([message,layout_count],[1]),
                               ([row_count],[1]), ([message,{**row_count,'has':None}],[1]),
                               ([message,row_count,layout_count],[1]), ([message,named_layout,row_count],[1])):
            self.assertEqual(browser_model.observation_findings(conditions,{'procedures':[{'steps':steps}]}),missing)
        ambiguous = {'region_counts':{'table':2,'grid':0}}
        self.assertNotIn('collection_observation',browser_model.expected_conditions(scenario,description,ambiguous)[0])
        scenario['steps'] = ['Leave Asset code empty and click Submit']
        actions = browser_obligations.approved_screen_actions('',scenario['steps'],['Submit'])
        conditions = browser_model.expected_conditions(scenario,description,interface,actions)
        submit = {'op':'click','target':browser_obligations.current_button('Submit')}
        for steps, missing in (([submit,message,row_count],[]), ([message,submit,message,row_count],[1])):
            self.assertEqual(browser_model.observation_findings(conditions,{'procedures':[{'steps':steps}]}),missing)

    def test_click_scoped_visibility_requires_the_approved_result_in_its_procedure(self):
        description = ('The "Northern route" button shows "North dispatch". '
                       'The "Central route" button shows "Central dispatch".')
        scenario = {'kind':'normal','steps':['Click Northern route','Click Central route'],
                    'expected':('After clicking Northern route, North dispatch is visible. '
                                'After clicking Central route, Central dispatch is visible.')}
        actions = browser_obligations.approved_screen_actions(description,scenario['steps'],[])
        conditions = browser_model.expected_conditions(scenario,description,screen_actions=actions)
        self.assertEqual([(row['visible_observation']['source_step'],row['visible_observation']['target_text'])
                          for row in conditions],[(1,'North dispatch'),(2,'Central dispatch')])
        doc = document()
        doc['content']['requirements'][0].update(description=description,scenarios=[scenario])
        with patch.object(code_model,'request_json',return_value={'error':'Stop after emitting the schema'}) as client:
            with self.assertRaises(model.ModelError):
                browser_model.generate(doc)
        entries = client.call_args.kwargs['schema']['anyOf'][0]['properties']['procedures']['prefixItems']
        self.assertEqual([entry['properties']['observation']['properties']['target']['properties']['value']['const']
                          for entry in entries],['North dispatch','Central dispatch'])
        north = {'op':'click','target':browser_obligations.current_button('Northern route')}
        central = {'op':'click','target':browser_obligations.current_button('Central route')}
        result = {'op':'expect','target':{'by':'text','value':'North dispatch'},'property':'visible','value':True}
        second = {**result,'target':{'by':'text','value':'Central dispatch'}}
        for steps, missing in (([north,result],[]),([result,north],[1]),
                               ([north,{**result,'target':north['target']}],[1])):
            plan = {'procedures':[{'steps':steps},{'steps':[central,second]}]}
            self.assertEqual(browser_model.observation_findings(conditions,plan),missing)
        repeated = {**actions,2:[actions[1][0]]}
        self.assertNotIn('visible_observation',browser_model.expected_conditions(
            scenario,description,screen_actions=repeated)[0])
        repeated_scenario = {**scenario,'steps':['Click Northern route','Click Northern route again'],
                             'expected':'After the second click, North dispatch is visible.'}
        condition, = browser_model.expected_conditions(repeated_scenario,description,screen_actions=repeated)
        self.assertEqual(condition['visible_observation']['source_step'],2)
        for last, missing in (([north,result],[]),([result,north],[1]),([north],[1])):
            self.assertEqual(browser_model.observation_findings([condition],
                {'procedures':[{'steps':[north,result]},{'steps':last}]}),missing)
        self.assertNotIn('visible_observation',browser_model.expected_conditions(
            repeated_scenario,description,screen_actions={2:repeated[2]})[0])

    def test_replacement_conditions_require_both_values_after_each_checkpoint(self):
        scenario = {'steps':['Enter Slate in Finish and click Add sample',
                             'Enter Pearl in Finish and click Apply finish',
                             'Reload the page', 'Click Clear selection and reload the page'],
                    'expected':'Pearl replaces Slate after saving. Pearl is visible and Slate is absent after the first reload.'}
        actions = browser_obligations.approved_screen_actions(
            '',scenario['steps'],['Add sample','Apply finish','Clear selection'])
        conditions = browser_model.expected_conditions(scenario,screen_actions=actions)
        new = {'op':'expect','target':{'by':'text','value':'Pearl'},'property':'visible','value':True}
        old = {'op':'expect','target':{'by':'text','value':'Slate'},'property':'count','value':0}
        click = {'op':'click','target':browser_obligations.current_button('Apply finish')}
        reload = {'op':'reload'}
        for stored, reloaded, missing in (([click,new,old],[reload,new,old],[]), ([click,new],[reload,new,old],[1]),
                                          ([click,new,old],[old,reload,new],[2]), ([click,new,old],[],[2])):
            plan = {'procedures':[{'steps':s} for s in ([],stored,reloaded,[reload,new,old])]}
            self.assertEqual(browser_model.observation_findings(conditions,plan),missing)

    def test_collection_plan_schema_pairs_rows_with_the_observed_list_role(self):
        doc = document()
        requirement = doc['content']['requirements'][0]
        requirement['description'] = 'Each entry has a button labelled Open.'
        requirement['scenarios'] = [{'kind': 'normal', 'steps': ['Clear the selection.'],
                                     'expected': 'The list is empty.'}]
        for counts, expected in (({'list': 1, 'listbox': 0}, [('list', 'listitem')]),
                                 ({'list': 0, 'listbox': 1}, [('listbox', 'option')]),
                                 ({'list': 2, 'listbox': 0}, [('list', 'listitem'), ('listbox', 'option')]),
                                 ({'list': 0, 'listbox': 0}, [('list', 'listitem'), ('listbox', 'option')])):
            interface = {'controls': [], 'region_counts': counts}
            with patch.object(code_model, 'request_json', return_value={'error': 'stop after schema'}) as client:
                with self.assertRaises(model.ModelError):
                    browser_model.generate(doc, ui_interface=interface)
            block, = client.call_args.kwargs['schema']['anyOf'][0]['properties']['procedures']['prefixItems']
            schema = block['properties']['observation']
            pairs = [(variant['properties']['within']['properties']['value']['enum'][0],
                      variant['properties']['target']['properties']['value']['enum'][0])
                     for variant in schema.get('anyOf', [schema])]
            self.assertEqual(pairs, expected)
            if len(expected) == 1:
                self.assertNotIn('name', schema['properties']['within']['properties'])

    def test_table_presence_and_reload_absence_require_the_same_observed_scope(self):
        scenario = {'steps': ['Amber is listed.', 'Reload the page.'],
                    'expected': 'After reload, Amber is not in the table.'}
        interface = {'region_counts': {'table': 1, 'grid': 0}}
        conditions = browser_model.expected_conditions(scenario, ui_interface=interface)
        scope = {'by': 'role', 'value': 'table'}
        present = {'op': 'expect', 'target': {'by': 'text', 'value': 'Amber'}, 'within': scope,
                   'property': 'visible', 'value': True}
        absent = {**present, 'property': 'count', 'value': 0}
        for earlier, later, missing in ((scope, scope, []), ({**scope, 'name': 'table'}, scope, [1]),
                                        (scope, {'by': 'role', 'value': 'grid'}, [1])):
            self.assertEqual(browser_model.observation_findings(conditions, {'procedures': [
                {'steps': [{**present, 'within': earlier}]},
                {'steps': [{'op': 'reload'}, {**absent, 'within': later}]},
            ]}), missing)
        for uncertain in ({'region_counts': {'table': 1}}, {**interface, 'truncated': True},
                          {**interface, 'discovery_errors_present': True}):
            row, = browser_model.expected_conditions(scenario, ui_interface=uncertain)
            self.assertNotIn('observed_scope', row['negative_observation'])

    def test_business_list_resolves_to_an_observed_table_only_with_unique_evidence(self):
        scenario = {'steps': ['Clear entries.'], 'expected': 'The list is empty.'}
        description = 'Each entry has a button labelled Open.'
        counts = {'list': 0, 'listbox': 0, 'table': 1, 'grid': 0}
        condition, = browser_model.expected_conditions(scenario, description, {'region_counts': counts})
        obligation = condition['collection_observation']
        self.assertEqual(obligation['observed_scope'], {'by': 'role', 'value': 'table'})
        schema = browser_obligations.collection_observation_schema(obligation)
        self.assertEqual(schema['properties']['target']['properties']['value']['enum'], ['row'])
        for context in ({'region_counts': {**counts, 'list': 1}}, {'region_counts': counts, 'truncated': True},
                        {'region_counts': {'table': 1, 'grid': 0}}):
            condition, = browser_model.expected_conditions(scenario, description, context)
            self.assertNotIn('observed_scope', condition['collection_observation'])

    def test_approved_editor_button_presence_precedes_click_and_survives_its_failure(self):
        description = 'Opening a row presents its title in the Title field and a Commit button.'
        procedure = 'Click Open in the Draft note row, then enter Final note in Title, then click Commit.'
        obligation, = browser_obligations.approved_prefills(description, [procedure])
        field = {'by': 'label', 'value': 'Title'}
        button = {'by': 'role', 'value': 'button', 'name': 'Commit'}
        steps = [{'op': 'click', 'target': {'by': 'role', 'value': 'button', 'name': 'Open'}},
                 {'op': 'expect', 'target': field, 'property': 'value', 'value': 'Draft note'},
                 {'op': 'fill', 'target': field, 'value': 'Final note'},
                 {'op': 'click', 'target': button}]
        browser_obligations.observe_editor_button(description, procedure, obligation, steps)
        self.assertEqual(steps[3], {'op': 'expect', 'target': button, 'property': 'present', 'value': True})
        case = {'id': 'REQ-001:1', 'steps': steps}
        plan = {'cases': [case]}
        for count in (0, 2):
            evidence = observations(plan)
            responses = evidence['cases'][0]['responses']
            responses[3].update(actual=bool(count), count=count, box=None,
                                error='' if count else 'Observation timeout: present')
            responses[4].update(error='Click target missing or ambiguous')
            result, = browser_plan.evaluate(plan, evidence)
            self.assertEqual(result['mismatch_steps'], [] if count else [4])
            self.assertEqual(result['incomplete_steps'], [5])

    def test_display_message_defined_by_requirement_needs_positive_observation(self):
        scenario = {'steps': ['Open the form.', 'Submit an expired request.'], 'expected': 'Request expired is visible.'}
        conditions = browser_model.expected_conditions(scenario, 'Show Request expired for an expired request.')
        message = {'op': 'expect', 'target': {'by': 'text', 'value': 'Request expired'},
                   'property': 'visible', 'value': True}
        for steps, missing in (([message], []), ([{**message, 'value': False}], [1])):
            self.assertEqual(browser_model.observation_findings(conditions, {'procedures': [
                {'steps': [message]}, {'steps': steps},
            ]}), missing)
        self.assertNotIn('visible_observation', browser_model.expected_conditions(scenario, 'Open a form.')[0])

    def test_explicit_visible_value_after_reload_requires_post_reload_evidence(self):
        scenario = {'steps': ['Enter Amber in Title.', 'Reload the page.'],
                    'expected': 'After reload, Amber is visible in the table.'}
        conditions = browser_model.expected_conditions(scenario)
        check = {'op': 'expect', 'target': {'by': 'text', 'value': 'Amber'}, 'property': 'visible', 'value': True,
                 'within': {'by': 'role', 'value': 'table'}}
        reload = {'op': 'reload'}
        for steps, expected in (([reload, check], []), ([check, reload], [1]),
                                ([reload, {**check, 'property': 'count', 'value': 1}], [1]),
                                ([reload, {**check, 'target': {'by': 'text', 'value': 'Old value'}}], [1])):
            self.assertEqual(browser_model.observation_findings(conditions, {'procedures': [
                {'steps': [check]}, {'steps': steps}]}), expected)

    def test_reload_observation_schema_keeps_both_current_presence_and_previous_absence(self):
        scenario = {'kind': 'normal', 'steps': ['Enter Amber, replacing Bronze.', 'Reload the page.'],
                    'expected': 'After reload, Amber is visible in the table. After reload, Bronze is not in the table.'}
        doc = document()
        doc['content']['requirements'][0]['scenarios'] = [scenario]
        with patch.object(code_model, 'request_json', return_value={'error': 'stop after schema'}) as client:
            with self.assertRaises(model.ModelError):
                browser_model.generate(doc)
        _, after = client.call_args.kwargs['schema']['anyOf'][0]['properties']['procedures']['prefixItems']
        self.assertIn('after_observation', after['required'])
        absence = after['properties']['observation']
        presence, = after['properties']['after_observation']['prefixItems']
        self.assertEqual(absence['properties']['target']['properties']['value']['const'], 'Bronze')
        self.assertEqual(presence['properties']['target']['properties']['value']['const'], 'Amber')
        region = {'by': 'role', 'value': 'table'}
        absent = {'op': 'expect', 'target': {'by': 'text', 'value': 'Bronze'}, 'within': region,
                  'property': 'count', 'value': 0}
        present = {**absent, 'target': {'by': 'text', 'value': 'Amber'}, 'property': 'visible', 'value': True}
        reload = {'op': 'reload'}
        proposal = browser_model.expand_observations({'procedures': [
            {'source_step': 1, 'rationale': 'enter', 'steps': [], 'observation': present},
            {'source_step': 2, 'rationale': 'reload', 'steps': [reload],
             'observation': absent, 'after_observation': [present]},
        ]})
        self.assertEqual(proposal['procedures'][1]['steps'], [reload, absent, present])
        self.assertEqual(browser_model.observation_findings(browser_model.expected_conditions(scenario), proposal), [])

    def test_approved_prefill_must_be_observed_between_action_and_overwrite(self):
        description = 'Opening a row presents its title in the Title field.'
        procedures = ['Click Open in the Draft note row, then enter Final note in Title.']
        obligation, = browser_obligations.approved_prefills(description, procedures)
        self.assertEqual(obligation, {'source_step': 1, 'button': 'Open', 'label': 'Title', 'value': 'Draft note'})
        field = {'by': 'label', 'value': 'Title:'}
        opening = {'op': 'click', 'target': {'by': 'role', 'value': 'button', 'name': 'Open'}}
        check = {'op': 'expect', 'target': field, 'property': 'value', 'value': 'Draft note'}
        fill = {'op': 'fill', 'target': field, 'value': 'Final note'}
        self.assertTrue(browser_obligations.observes_prefill(obligation, [opening, check, fill]))
        for sequence in ([check, opening, fill], [opening, fill, check], [opening, {**check, 'value': 'Final note'}, fill]):
            self.assertFalse(browser_obligations.observes_prefill(obligation, sequence))
        self.assertEqual(browser_obligations.approved_prefills('Enter the title manually.', procedures), [])

    def test_procedure_compiler_preserves_obligations_without_model_selected_ordinals(self):
        case=PLAN['cases'][0];scenario=verification_plan.scenarios(document())[case['id']]
        self.assertEqual(browser_model.compile_case(proposal(case),case['id'],scenario),case)
        wrong=proposal(case);wrong['procedures'][1]['steps'][-1]['value']='999'
        compiled=browser_model.compile_case(wrong,case['id'],scenario)
        self.assertEqual(compiled['steps'][6]['value'],'999')
        for change in (lambda p:p['procedures'].pop(),
                       lambda p:p['procedures'][0].update(source_step=99),
                       lambda p:p['procedures'][0].update(steps=[]),
                       lambda p:p['procedures'][0].update(steps=[{'op':'click'}])):
            bad=proposal(case);change(bad)
            with self.assertRaises(ValueError):browser_model.compile_case(bad,case['id'],scenario)

    def test_symbolic_text_samples_preserve_plan_and_enforce_approved_lengths(self):
        plan=copy.deepcopy(PLAN);plan['cases'][0]['steps'][2]['value']={'$sample_text':17}
        doc=document();doc['content']['requirements'][0]['scenarios'][0]['steps'][1]='Fill 17 characters'
        verification_plan.validate(plan,doc)
        self.assertEqual(len(browser_plan.concrete(plan['cases'][0])['steps'][2]['value']),17)
        self.assertIsInstance(plan['cases'][0]['steps'][2]['value'],dict)
        doc['content']['requirements'][0]['scenarios'][0]['steps'][1]='Fill 18 characters'
        with self.assertRaises(ValueError):verification_plan.validate(plan,doc)


if __name__=='__main__':unittest.main()
