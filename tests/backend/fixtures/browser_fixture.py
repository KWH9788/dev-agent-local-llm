"""Internal interpreter/DB fixtures, never supplied to the product's model context."""
import copy
import re
from dev_agent.engines.development.generation import code_model
from tests.fixtures.ui_fixture import STATIC

IMPLEMENTATION={'runtime':'python-3.12-stdlib','reason':'Browser memory UI','interface':'browser-static'}


def target(by,value,name=None):
    result={'by':by,'value':value}
    if name:result['name']=name
    return result


def action(op,by,target_value,**args):return {'op':op,'target':target(by,target_value),**args}
def click(name):return {'op':'click','target':target('role','button',name)}
def expect(by,value,prop,expected):return action('expect',by,value,property=prop,**{'value':expected})


def value(expected):return expect('label','Value','text',str(expected))
def amount(expected):return expect('label','Amount','value',str(expected))
def fill(text):return action('fill','label','Amount',**{'value':text})


PLAN={'schema_version':6,'cases':[
    {'id':'REQ-001:1','steps':[value(0),amount(1),fill('2'),click('Add'),value(2),click('Add'),value(4),click('Reset'),value(0),amount(1)],
     'coverage':[{'source_step':1,'step_indices':[1,2],'rationale':'Initial output and amount'},
                 {'source_step':2,'step_indices':[3,4,5,6,7],'rationale':'Both additions change the observed value'},
                 {'source_step':3,'step_indices':[8,9,10],'rationale':'Reset restores output and input'}]},
    {'id':'REQ-001:2','steps':[fill('0'),click('Add'),value(0),expect('role','alert','text','Invalid amount'),
        click('Reset'),value(0),amount(1),expect('role','alert','text','')],
     'coverage':[{'source_step':1,'step_indices':[1,2,3,4],'rationale':'Invalid input leaves value unchanged and shows error'},
                 {'source_step':2,'step_indices':[5,6,7,8],'rationale':'Reset clears error and restores both fields'}]},
    {'id':'REQ-001:3','access':'public','steps':[click('Add'),value(1)],
     'coverage':[{'source_step':1,'step_indices':[1,2],'rationale':'Fresh unauthenticated user can add the default amount'}]}]}


def content():
    return {'purpose':'Input and visible state fixture','roles':[{'name':'User','permissions':['Use without authentication']}],
        'in_scope':['Memory UI'],'out_of_scope':['Persistence','External API','Accounts'],'open_questions':[],
        'requirements':[{'title':'Add and reset','description':'Value initially 0, Amount initially 1. Add accepts single digits 1..9. Reset restores defaults and clears Invalid amount alert.',
            'scenarios':[{'kind':'normal','steps':['Open screen','Enter 2 and click Add twice','Click Reset'],
                          'expected':'Value 0 and Amount 1 initially; value 2 then 4 after additions; reset value 0 and amount 1.'},
                         {'kind':'exception','steps':['Enter 0 and click Add','Click Reset'],
                          'expected':'Value remains 0 with Invalid amount alert. Reset clears alert and restores Value 0 and Amount 1.'},
                         {'kind':'permission','steps':['Use Add without authentication'],
                          'expected':'No account or credentials are required; default addition shows Value 1.'}]}]}


def document():
    result={'content':content()};result['content']['requirements'][0]['id']='REQ-001'
    return result


def proposal(case):
    """Expanded proposal for an independently written fixed plan."""
    blocks=[]
    for entry in case['coverage']:
        steps=[copy.deepcopy(case['steps'][i-1]) for i in entry['step_indices']]
        assert steps[-1]['op'] in ('expect','http')
        blocks.append({'source_step':entry['source_step'],'rationale':entry['rationale'],
                       'steps':steps})
    value={'id':case['id'],'procedures':blocks}
    if 'access' in case:value['access']=case['access']
    return value


def model_proposal(case):
    value = proposal(case)
    for block in value['procedures']:
        block['observation'] = block['steps'].pop()
    return value


def files(broken=False):
    assets=copy.deepcopy(STATIC)
    if broken:assets['static/js/main.js']=assets['static/js/main.js'].replace('value.textContent=Number(value.textContent)+Number(amount.value);','value.textContent=Number(value.textContent);')
    return code_model.validate_artifact({'implementation':IMPLEMENTATION,'files':{**assets,'README.md':'Synthetic UI fixture',
        'test_app.py':'import unittest\nclass AssetTest(unittest.TestCase):\n def test_source(self):\n  from pathlib import Path\n  self.assertTrue(Path("static/index.html").is_file())\n'}})[0]


def review(case,status='covered',reason='Synthetic independent review of the frozen interpreter plan'):
    expected=content()['requirements'][0]['scenarios'][int(case['id'].split(':')[-1])-1]['expected']
    parts=[part for part in re.split(r'(?<=[.!?;])\s+|\n+',expected) if part.strip()]
    observations=[{'source_step':block['source_step'],'step_index':i}
        for block in proposal(case)['procedures'] for i,step in enumerate(block['steps'],1) if step['op'] in ('expect','http')]
    return {'expected_conditions':[{'condition_index':i,'scope':'specific','status':status,'reason':reason,'observations':observations}
            for i in range(1,len(parts)+1)],
        'procedures':[{'source_step':block['source_step'],'status':status,
        'checked_steps':[i for i,step in enumerate(block['steps'],1) if step['op'] in ('expect','http')],
        'reason':reason} for block in proposal(case)['procedures']]}
