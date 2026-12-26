"""Frozen internal app/plan pairs for the real interpreter, separate from model inference."""
import copy
import hashlib
import json
import sys
from uuid import uuid4

from dev_agent.engines.qa.verification import browser_model, browser_obligations
from dev_agent.engines.qa.verification import verification_plan
from tests.fixtures.browser_fixture import PLAN,IMPLEMENTATION,document,files,value,proposal
from tests.fixtures import browser_storage_fixture
from tests.fixtures.ui_fixture import attach
from tests.fixtures.verification_fixture import NODE_FIXED,NODE_IMPLEMENTATION


def manifest(runtime,variant):
    if variant in ('setup-checkpoints', 'setup-export-stuck', 'setup-help-hidden'):
        doc = document()
        description = 'The "Export" button is enabled only when "Preview ready" is displayed.'
        scenario = {'kind': 'normal', 'steps': ['Open the setup screen', 'Click Next', 'Click Back'],
                    'expected': ('Initially Choose a file → after clicking Next, Preview ready → '
                                 'after clicking Back, Choose a file. Help is always visible.')}
        doc['content']['requirements'][0].update(description=description, scenarios=[scenario])
        source = files()
        source['static/index.html'] = '''<!doctype html><main>
<p id="stage">Choose a file</p><p id="help">Help</p>
<button id="next">Next</button><button id="back">Back</button><button id="export" disabled>Export</button>
<script src="/static/js/main.js"></script></main>'''
        script = '''const stage = document.querySelector('#stage');
const exportButton = document.querySelector('#export');
const help = document.querySelector('#help');
document.querySelector('#next').onclick = () => {
  stage.textContent = 'Preview ready';
  exportButton.disabled = false;
};
document.querySelector('#back').onclick = () => {
  stage.textContent = 'Choose a file';
  exportButton.disabled = true;
};'''
        if variant == 'setup-export-stuck':
            script = script.replace('  exportButton.disabled = false;', '')
        elif variant == 'setup-help-hidden':
            script = script.replace("  stage.textContent = 'Preview ready';", "  stage.textContent = 'Preview ready';\n  help.hidden = true;")
        source['static/js/main.js'] = script

        def visible(text):
            return {'op': 'expect', 'target': {'by': 'text', 'value': text}, 'property': 'visible', 'value': True}

        def click(name):
            return {'op': 'click', 'target': browser_obligations.current_button(name)}

        blocks = [[visible('Choose a file'), visible('Help')],
                  [click('Next'), visible('Preview ready'), visible('Help')],
                  [click('Back'), visible('Choose a file'), visible('Help')]]
        candidate = {'id': 'REQ-001:1', 'procedures': [
            {'source_step': index, 'rationale': purpose, 'steps': steps}
            for index, (purpose, steps) in enumerate(zip(scenario['steps'], blocks), 1)]}
        conditions = browser_model.expected_conditions(scenario, description)
        browser_obligations.add_checkpoint_controls(conditions, candidate['procedures'])
        assert not browser_model.observation_findings(conditions, candidate)
        browser_model.validate_throughout(
            {'condition_index': 2, 'observations': [{'source_step': 1, 'step_index': len(blocks[0])}]}, candidate)
        plan = {'schema_version': 6, 'cases': [browser_model.compile_case(candidate, 'REQ-001:1', scenario)]}
        return bundle(doc, plan, source, IMPLEMENTATION)

    public_visit = variant in ('visit-public-created', 'visit-public-hidden')
    if public_visit or variant in ('visit-blank-rejected', 'visit-blank-stored', 'visit-blank-silent'):
        doc = document()
        description = ('Label the visit input Visitor. Provide an Add visit button. '
                       'Each saved visit is visible with its own Check out button. '
                       'Show "Enter a visitor name" for an empty submission.')
        scenario = {'kind':'exception','steps':['Attempt to add a blank visit'],
                    'expected':'Enter a visitor name is visible and no visit is saved.'}
        if public_visit:
            scenario.update(kind='permission',steps=['Open without credentials and add a visit'],
                            expected='The visit is visible without entering credentials.')
        doc['content']['requirements'][0].update(description=description,scenarios=[scenario])
        source = files()
        source['static/index.html'] = '''<!doctype html><main>
<label>Visitor<input id="visitor"></label><button id="add">Add visit</button>
<p role="alert" id="error"></p><ul id="visits"></ul>
<script src="/static/js/main.js"></script></main>'''
        script = '''const visits = JSON.parse(localStorage.getItem('visits') || '[]');
const error = document.querySelector('#error');
function render() {
  document.querySelector('#visits').replaceChildren(...visits.map(name => {
    const row = document.createElement('li');
    const checkout = document.createElement('button');
    checkout.textContent = 'Check out';
    row.append(name, checkout);
    return row;
  }));
}
render();
document.querySelector('#add').onclick = () => {
  const name = document.querySelector('#visitor').value.trim();
  if (!name) {
    error.textContent = 'Enter a visitor name';
    return;
  }
  visits.push(name);
  localStorage.setItem('visits', JSON.stringify(visits));
  render();
};'''
        if variant == 'visit-blank-stored':
            script = script.replace('    return;\n', '')
        if variant == 'visit-blank-silent':
            script = script.replace("    error.textContent = 'Enter a visitor name';\n", '')
        if variant == 'visit-public-hidden':
            script = script.replace('  render();\n};', '};')
        source['static/js/main.js'] = script
        actions = browser_obligations.approved_screen_actions(description,scenario['steps'],[])
        steps = [{'op':'fill','target':{'by':'label','value':'Visitor'},'value':'Alex Grey' if public_visit else ''},
                 {'op':'click','target':browser_obligations.current_button('Add visit')}]
        if public_visit:
            assert browser_obligations.approved_public_creation(scenario,actions[1])
            steps.extend(browser_obligations.public_creation_checks(steps))
        else:
            checkpoint = browser_obligations.approved_blank_submission(scenario,description,actions[1])
            assert checkpoint
            steps.extend(browser_obligations.blank_submission_checks(checkpoint))
        candidate = {'id':'REQ-001:1','procedures':[{'source_step':1,'rationale':scenario['steps'][0],'steps':steps}]}
        if public_visit:
            candidate['access'] = 'public'
        case = browser_model.compile_case(candidate,'REQ-001:1',scenario)
        return bundle(doc,{'schema_version':6,'cases':[case]},source,browser_storage_fixture.STORAGE_IMPLEMENTATION)
    if variant in ('editor-readback-current', 'editor-readback-stale'):
        doc = document()
        requirement = doc['content']['requirements'][0]
        description = ('Initially, show "Narrow". The editor prefills the field with the current value. '
                       'Apply shows Revise again.')
        scenario = {'kind':'normal','steps':['Click Revise','Enter Wide','Click Apply'],
                    'expected':'The display reads Wide after applying the change.'}
        requirement.update(description=description,scenarios=[scenario])
        source = files()
        source['static/index.html'] = '''<!doctype html><main>
<p>Narrow</p><button>Revise</button><section hidden><input aria-label="Span"><button>Apply</button></section>
<script src="/static/js/main.js"></script></main>'''
        source['static/js/main.js'] = '''
const summary = document.querySelector('p'), panel = document.querySelector('section');
const input = panel.querySelector('input'), open = document.querySelector('button');
open.onclick = () => { input.value = summary.textContent; open.hidden = true; panel.hidden = false; };
panel.querySelector('button').onclick = () => { summary.textContent = input.value; panel.hidden = true; open.hidden = false; };
'''
        if variant == 'editor-readback-stale':
            source['static/js/main.js'] = source['static/js/main.js'].replace('input.value = summary.textContent', 'input.value = "Narrow"')
        field = {'by':'input','value':'editable'}
        filled = {'op':'expect','target':field,'property':'value','value':'Wide'}
        revise, apply = [{'op':'click','target':browser_obligations.current_button(name)} for name in ('Revise','Apply')]
        shown = {'op':'expect','target':{'by':'text','value':'Wide'},'property':'visible','value':True}
        blocks = [[revise,{**filled,'value':'Narrow'}], [{'op':'fill','target':field,'value':'Wide'},filled], [apply,shown]]
        candidate = {'id':'REQ-001:1','procedures':[
            {'source_step':i,'rationale':text,'steps':steps}
            for i,(text,steps) in enumerate(zip(scenario['steps'], blocks),1)]}
        browser_obligations.require_initial_display(browser_obligations.approved_initial_display(description),candidate['procedures'])
        readback = browser_obligations.approved_editor_readback(description,scenario,{1:'Revise',3:'Apply'})
        browser_obligations.observe_editor_readback(description,scenario,candidate['procedures'],readback)
        case = browser_model.compile_case(candidate,'REQ-001:1',scenario)
        return bundle(doc,{'schema_version':6,'cases':[case]},source,IMPLEMENTATION)
    checkpoints_variant = variant in ('replacement-checkpoints','replacement-stale-prefill')
    if variant in ('replacement-committed', 'replacement-appended') or checkpoints_variant:
        doc = browser_storage_fixture.document()
        requirement = doc['content']['requirements'][0]
        requirement['description'] = 'Saving replaces the selected location.'
        scenario = {'kind':'normal','steps':['Create an asset','Edit it and save a different location','Reload the page'],
                    'expected':'The replacement is visible after reload and the original is absent.'}
        requirement['scenarios'] = [scenario]
        source = browser_storage_fixture.files()
        script = source['static/main.js'].replace(
            "items.textContent = records.filter(value => value.includes(filter.value)).join(', ');",
            "items.replaceChildren(...records.map(value => { const row = document.createElement('span');"
            " row.textContent = value; return row; }));")
        if variant == 'replacement-appended':
            script = script.replace('[name, ...records.slice(1)]', '[...records, name]')
        if checkpoints_variant:
            requirement['description'] = ('Label the item input Item. Provide an Add button. '
                'Each saved item is visible with its own Edit and Delete buttons. '
                'Edit puts the selected name in Item and enables a Rename button. Saving replaces the selected name.')
            scenario.update(steps=['Create one item','Edit it and save a different name','Reload the page'],
                            expected='The original name is visible after creation. The replacement survives a reload.')
            for button in ('edit','delete','rename'):
                source['static/index.html'] = source['static/index.html'].replace(
                    f'<button id="{button}">',f'<button id="{button}" hidden>')
            script = script.replace('function render() {', '''function render() {
  document.querySelector('#edit').hidden = !records.length;
  document.querySelector('#delete').hidden = !records.length;
  document.querySelector('#rename').hidden = true;''')
            script = script.replace("item.value = records[0] || '';",
                "item.value = records[0] || ''; document.querySelector('#rename').hidden = false;")
            if variant == 'replacement-stale-prefill':
                script = script.replace("item.value = records[0] || '';", "item.value = '';")
        source['static/main.js'] = script
        field = {'by':'label','value':'Item'}
        add, edit, rename = [{'op':'click','target':browser_obligations.current_button(name)}
                             for name in ('Add', 'Edit', 'Rename')]
        old = {'op':'expect','target':{'by':'text','value':'Quartz'},'property':'visible','value':True}
        procedures = [
            [{'op':'fill','target':field,'value':'Quartz'},add,old],
            [edit,{'op':'fill','target':field,'value':'Ochre'},rename,
             {**old,'target':{'by':'text','value':'Ochre'}}],
            [{'op':'reload'}],
        ]
        candidate = {'id':'REQ-001:1','procedures':[
            {'source_step':i,'rationale':text,'steps':steps}
            for i,(text,steps) in enumerate(zip(scenario['steps'], procedures),1)]}
        transitions = [{'source_step':2}]
        checkpoints = None
        if checkpoints_variant:
            description = requirement['description']
            transitions = browser_obligations.approved_editor_transitions(description,scenario['steps'])
            actions = browser_obligations.approved_screen_actions(description,scenario['steps'],['Add'])
            checkpoints = browser_obligations.approved_edit_checkpoints(description,scenario['expected'],actions,transitions)
            assert checkpoints
            browser_obligations.observe_editor_transition(transitions[0],procedures[1])
        browser_obligations.observe_persisted_replacement(
            requirement['description'],scenario['steps'],candidate['procedures'],transitions,checkpoints=checkpoints)
        case = browser_model.compile_case(candidate,'REQ-001:1',scenario)
        return bundle(doc,{'schema_version':6,'cases':[case]},source,browser_storage_fixture.STORAGE_IMPLEMENTATION)
    if variant in ('retained-display', 'changed-display', 'closed-editor-on-rejection'):
        doc = document()
        requirement = doc['content']['requirements'][0]
        requirement['description'] = ("초기에는 '배송 구역 전체'를 표시한다. 편집 조작 이름은 정확히 '구역 편집'이다. "
                                      "제출 조작 이름은 정확히 '적용'이다. 빈 입력은 '구역을 입력해 주세요.'를 표시한다.")
        scenario = {'kind':'exception',
                    'steps':['구역 편집을 누른다','배송 구역을 비운다','적용을 누른다'],
                    'expected':'구역을 입력해 주세요. 문구가 표시되며 확정된 배송 구역 전체와 편집 상태가 유지된다.'}
        requirement['scenarios'] = [scenario]
        source = files()
        source['static/index.html'] = '''<!doctype html><html lang="ko"><body>
<p id="summary">배송 구역 전체</p><button id="open">구역 편집</button>
<section hidden><input aria-label="배송 구역" value="전체"><button id="apply">적용</button></section>
<p id="message" hidden>구역을 입력해 주세요.</p><script src="/static/js/main.js"></script></body></html>'''
        source['static/js/main.js'] = '''
const summary = document.querySelector('#summary');
document.querySelector('#open').onclick = () => {
    document.querySelector('section').hidden = false;
    summary.hidden = true;
};
document.querySelector('#apply').onclick = () => {
    if (!document.querySelector('input').value) {
        document.querySelector('#message').hidden = false;
    }
};
'''
        if variant == 'changed-display':
            source['static/js/main.js'] = source['static/js/main.js'].replace(
                "document.querySelector('#message').hidden = false;",
                "document.querySelector('#message').hidden = false; summary.textContent = '배송 구역 없음';")
        if variant == 'closed-editor-on-rejection':
            source['static/js/main.js'] = source['static/js/main.js'].replace(
                "document.querySelector('#message').hidden = false;",
                "document.querySelector('#message').hidden = false; document.querySelector('section').hidden = true;")
        editable = {'by':'input','value':'editable'}
        procedures = [
            [{'op':'click','target':browser_obligations.current_button('구역 편집')}],
            [{'op':'fill','target':editable,'value':''}],
            [{'op':'click','target':browser_obligations.current_button('적용')}],
        ]
        candidate = {'id':'REQ-001:1','procedures':[
            {'source_step':i,'rationale':text,'steps':steps}
            for i,(text,steps) in enumerate(zip(scenario['steps'], procedures),1)]}
        description = requirement['description']
        actions = browser_obligations.approved_screen_actions(description,scenario['steps'],[])
        obligation = browser_obligations.approved_retained_edit(scenario,description,actions)
        assert obligation
        browser_obligations.observe_retained_edit(obligation,candidate['procedures'])
        case = browser_model.compile_case(candidate,candidate['id'],scenario)
        return bundle(doc,{'schema_version':6,'cases':[case]},source,IMPLEMENTATION)
    if variant.startswith('scoped-entry-'):
        doc = document()
        scenario = {'kind':'normal','steps':['Set the warehouse destination'],
                    'expected':'The warehouse shows East and the billing value stays Central.'}
        doc['content']['requirements'][0]['scenarios'] = [scenario]
        source = files()
        label = 'Destination code' if variant == 'scoped-entry-misnamed' else 'Destination'
        source['static/index.html'] = f'''<!doctype html><main>
<section aria-label="Warehouse"><input aria-label="{label}" value="West"></section>
<section aria-label="Billing"><input aria-label="Billing code" value="Central"></section>
</main>'''
        warehouse = {'by':'role','value':'region','name':'Warehouse'}
        billing = {'by':'role','value':'region','name':'Billing'}
        field = {'by':'role','value':'textbox'}
        read = {'op':'expect','target':field,'within':warehouse,'property':'value','value':'East'}
        steps = [{**read,'property':'accessible_name','value':'Destination'},
                 {**read,'target':{**field,'name':'Billing code'},'within':billing,'value':'Central'},
                 {'op':'fill','target':field,'value':'East',
                  'within':billing if variant == 'scoped-entry-wrong-field' else warehouse},
                 read, {**read,'within':billing,'value':'Central'}]
        candidate = {'id':'REQ-001:1','procedures':[
            {'source_step':1,'rationale':scenario['steps'][0],'steps':steps}]}
        case = browser_model.compile_case(candidate,candidate['id'],scenario)
        return bundle(doc,{'schema_version':6,'cases':[case]},source,IMPLEMENTATION)
    if variant.startswith('editable-name-'):
        doc = document()
        controls = {'normal':'<input type="number" aria-label="Weight">',
                    'mismatch':'<input type="search" aria-label="Lookup">',
                    'missing':'', 'ambiguous':'<input type="number" aria-label="Weight"><input aria-label="Notes">'}
        source = files()
        source['static/index.html'] = (
            '<!doctype html><main><button onclick="document.querySelector(\'section\').hidden=false">Open</button>'
            f'<section hidden>{controls[variant.removeprefix("editable-name-")]}</section></main>'
        )
        opening = {'op':'click','target':{'by':'role','value':'button','name':'Open'}}
        check = {'op':'expect','target':{'by':'input','value':'editable'},
                 'property':'accessible_name','value':'Weight'}
        doc['content']['requirements'][0]['scenarios'] = [{
            'kind':'normal','steps':['Open the editor'],
            'expected':'The editor opens with one input named Weight.'}]
        plan = {'schema_version':6,'cases':[{'id':'REQ-001:1','steps':[opening,check],
            'coverage':[{'source_step':1,'step_indices':[1,2],'rationale':'Open the editor and observe the input name'}]}]}
        return bundle(doc,plan,source,IMPLEMENTATION)
    if variant.startswith('accessible-name-'):
        doc = document()
        expected = 'Share: "updates"'
        actual = 'Share: "alerts"' if variant == 'accessible-name-mismatch' else expected
        checkbox = '<input type="checkbox" aria-labelledby="consent">'
        controls = {'accessible-name-missing': '', 'accessible-name-ambiguous': checkbox * 2}
        source = files()
        source['static/index.html'] = (
            f'<!doctype html><main><section aria-label="Preferences">'
            f'<span id="consent">{actual}</span>{controls.get(variant, checkbox)}</section>'
            f'<input type="checkbox" aria-label="Outside preferences"></main>'
        )
        step = {'op':'expect', 'target':{'by':'role','value':'checkbox'},
                'within':{'by':'role','value':'region','name':'Preferences'},
                'property':'accessible_name','value':expected}
        doc['content']['requirements'][0]['scenarios'] = [{
            'kind':'normal','steps':['Open Preferences'],
            'expected':f'The checkbox in Preferences has the accessible name {expected}.'}]
        visible = {'op':'expect','target':step['within'],'property':'visible','value':True}
        plan = {'schema_version':6,'cases':[{'id':'REQ-001:1','steps':[step,visible],
            'coverage':[{'source_step':1,'step_indices':[1,2],'rationale':'Observe the preferences control name'}]}]}
        return bundle(doc,plan,source,IMPLEMENTATION)
    if variant in ('storage-fixed','storage-volatile','storage-empty-editor','storage-uncommitted',
                   'storage-stale-view','editor-button-missing'):
        source=browser_storage_fixture.files()
        if variant=='editor-button-missing':
            source['static/index.html']=source['static/index.html'].replace('>Rename</button>', '>Apply</button>')
        if variant=='storage-volatile':
            source['static/main.js']=source['static/main.js'].replace(
                "localStorage.setItem('browser-list', JSON.stringify(next));", 'JSON.stringify(next);')
        if variant=='storage-empty-editor':
            source['static/main.js']=source['static/main.js'].replace("item.value = records[0] || '';", "item.value = '';")
        if variant=='storage-uncommitted':
            source['static/main.js']=source['static/main.js'].replace(
                "error.textContent = 'Storage write failed'; return;",
                "error.textContent = 'Storage write failed'; records = next; render(); return;")
        if variant=='storage-stale-view':
            source['static/main.js']=source['static/main.js'].replace(
                '() => withName(name => [...records, name]);',
                '() => withName(name => { records.push(name); return records; });')
        return bundle(browser_storage_fixture.document(),browser_storage_fixture.plan(),
                      source,browser_storage_fixture.STORAGE_IMPLEMENTATION)
    doc=document();plan=copy.deepcopy(PLAN)
    source=files()
    implementation=IMPLEMENTATION
    if runtime=='node-22-stdlib':
        source=attach(NODE_FIXED,runtime)
        implementation={**NODE_IMPLEMENTATION,'interface':'browser-ui'}
        scenario=doc['content']['requirements'][0]['scenarios'][2]
        scenario['steps']=['Open the public screen','Request GET /notes without API key','Inspect private file boundary']
        scenario['expected']='Public screen shows Value 0. GET /notes returns HTTP 401 application/json {}. Private file presence checks are all false.'
        private=['test_app.py','test_app.mjs','README.md','generation.json','input.json','/var/run/docker.sock']
        plan['cases'][2]={'id':'REQ-001:3','access':'restricted','steps':[value(0),
            {'op':'http','request':{'method':'GET','path':'/notes','headers':{},'body':None,
                'expected':{'status':401,'content_type':'application/json','format':'json','body':{}}}},
            {'op':'http','request':{'method':'GET','path':'/sandbox-check','headers':{},'body':None,
                'expected':{'status':200,'content_type':'application/json','format':'json','body':{p:False for p in private}}}}],
            'coverage':[{'source_step':i,'step_indices':[i],'rationale':reason} for i,reason in enumerate(
                ['Observe initial screen','Direct unauthenticated API denial','Observe no private mounts in customer process'],1)]}
    js=source['static/js/main.js']
    if variant in ('bad-event', 'bad-event-missing-control'):
        js=js.replace('value.textContent=Number(value.textContent)+Number(amount.value);','value.textContent=Number(value.textContent);')
        if variant=='bad-event-missing-control':
            source['static/index.html']=source['static/index.html'].replace('>Reset</button>','>Gone</button>')
    elif variant in ('dynamic-control','bound-control','bound-replaced','bound-ambiguous'):
        js=js.replace("error.textContent='';};", "error.textContent='';document.querySelector('#add').textContent='Added';};",1)
        js=js.replace("amount.value='1';error.textContent='';", "amount.value='1';error.textContent='';document.querySelector('#add').textContent='Add';")
        plan['cases'][0]['steps'][5]['target']['name']='Added'
        doc['content']['requirements'][0]['description']+=' A valid addition renames Add to Added; Reset restores Add.'
        doc['content']['requirements'][0]['scenarios'][0]['steps'][1]='Enter 2 and click Add then Added'
        if variant!='dynamic-control':
            plan['cases'][0]['steps'][5]['target']['name']='Add'
            for step in plan['cases'][0]['steps']:
                if step.get('target',{}).get('name')=='Add':step['target']['bind']='initial'
            plan['cases'][0]['steps'].insert(5,{'op':'expect','target':{'by':'role','value':'button','name':'Add','bind':'initial'},
                'property':'text','value':'Added'})
            plan['cases'][0]['coverage'][1]['step_indices']=[3,4,5,6,7,8]
            plan['cases'][0]['coverage'][2]['step_indices']=[9,10,11]
        if variant=='bound-replaced':js=js.replace("document.querySelector('#add').textContent='Added';",
            "const old=document.querySelector('#add');const replacement=old.cloneNode(true);replacement.onclick=old.onclick;old.replaceWith(replacement);replacement.textContent='Added';")
        if variant=='bound-ambiguous':source['static/index.html']=source['static/index.html'].replace('</body>','<button>Add</button></body>')
    elif variant=='compiled-literal':
        for index,case in enumerate(plan['cases']):
            raw=proposal(case)
            for block in raw['procedures']:
                for step in block['steps']:
                    if step['op']=='expect' and step['property']=='text' and step['target']=={'by':'label','value':'Value'}:
                        step['target']={'by':'text','value':step.pop('value')}
            scenario=verification_plan.scenarios(doc)[case['id']]
            plan['cases'][index]=browser_model.compile_case(raw,case['id'],scenario)
    elif variant=='hidden-output':source['static/styles/main.css']+='\noutput{display:none}'
    elif variant=='unreadable-property':
        # A technically valid label target resolves to output, which has no input value.
        plan['cases'][0]['steps'][1]['target']={'by':'label','value':'Value'}
    elif variant=='uneditable-control':
        source['static/index.html']=source['static/index.html'].replace('id="amount"','readonly id="amount"')
    elif variant in ('selection-fixed','selection-broken'):
        source['static/index.html']='''<!doctype html><html><body><h1>Choose a signal</h1>
<label><input type="radio" name="signal" value="alpha">Alpha</label>
<label><input type="radio" name="signal" value="beta">Beta</label>
<label><input type="radio" name="signal" value="gamma">Gamma</label>
<button id="reset">Reset</button><script src="/static/js/main.js"></script></body></html>'''
        js="document.querySelector('#reset').onclick=()=>{document.querySelectorAll('input').forEach(input=>input.checked=false);};"
        if variant=='selection-broken':js="document.querySelector('#reset').onclick=()=>{};"
        selected={'by':'role','value':'radio','checked':True}
        case={'id':'REQ-001:1','steps':[
            {'op':'expect','target':selected,'property':'count','value':0},
            {'op':'check','target':{'by':'role','value':'radio','name':'Beta'}},
            {'op':'expect','target':{'by':'role','value':'radio','name':'Beta'},'property':'checked','value':True},
            {'op':'expect','target':selected,'property':'count','value':1},
            {'op':'click','target':{'by':'role','value':'button','name':'Reset'}},
            {'op':'expect','target':selected,'property':'count','value':0}],
            'coverage':[{'source_step':i,'step_indices':indices,'rationale':why} for i,indices,why in (
                (1,[1],'Initially no selected signal'),(2,[2,3,4],'Beta is the only selected signal'),
                (3,[5,6],'Reset clears the entire selected set'))]}
        plan={'schema_version':5,'cases':[case]}
        doc['content']['requirements'][0]['scenarios']=[{'kind':'normal','steps':['Open screen','Choose Beta','Reset'],
            'expected':'Initially none selected; Beta selection is exclusive; Reset clears every choice.'}]
    elif variant=='plain-row-text':
        source['static/index.html'] = '''<!doctype html><html><body>
<ul><li id="record">Invoice 41 <button>Open</button></li></ul>
<button id="archive">Archive</button><script src="/static/js/main.js"></script></body></html>'''
        js = "document.querySelector('#archive').onclick=()=>document.querySelector('#record').remove();"
        item = {'by':'text', 'value':'Invoice 41'}
        steps = [
            {'op':'expect','target':item,'property':'visible','value':True},
            {'op':'click','target':{'by':'role','value':'button','name':'Archive'}},
            {'op':'expect','target':item,'property':'count','value':0},
        ]
        plan = {'schema_version':6,'cases':[{'id':'REQ-001:1','steps':steps,'coverage':[
            {'source_step':1,'step_indices':[1],'rationale':'Observe the record name beside its action'},
            {'source_step':2,'step_indices':[2,3],'rationale':'Observe record removal after archiving'}]}]}
        doc['content']['requirements'][0]['scenarios'] = [
            {'kind':'normal','steps':['Open the inbox.','Click Archive.'],
             'expected':'Invoice 41 is visible initially and is absent after archiving.'}]
    elif variant in ('scoped-removed', 'scoped-hidden', 'scoped-missing'):
        source['static/index.html'] = '''<!doctype html><html><body>
<ul id="active" aria-label="Active badges"><li>Amber badge <button>Details</button></li></ul>
<ul aria-label="Archive"><li><span>Amber badge</span><button>Details</button></li></ul>
<button id="dismiss">Dismiss</button><script src="/static/js/main.js"></script></body></html>'''
        effect = {'scoped-removed': 'list.firstElementChild.remove()', 'scoped-hidden': 'list.firstElementChild.hidden=true',
                  'scoped-missing': 'list.remove()'}[variant]
        js = f"document.querySelector('#dismiss').onclick=()=>{{const list=document.querySelector('#active');{effect};}};"
        item = {'by': 'text', 'value': 'Amber badge'}
        active = {'by': 'role', 'value': 'list', 'name': 'Active badges'}
        archive = {'by': 'role', 'value': 'list', 'name': 'Archive'}
        case = {'id': 'REQ-001:1', 'steps': [
            {'op': 'expect', 'target': item, 'within': active, 'property': 'visible', 'value': True},
            {'op': 'click', 'target': {'by': 'role', 'value': 'button', 'name': 'Dismiss'}},
            {'op': 'expect', 'target': item, 'within': active, 'property': 'count', 'value': 0},
            {'op': 'expect', 'target': item, 'within': archive, 'property': 'visible', 'value': True}],
            'coverage': [{'source_step': 1, 'step_indices': [1], 'rationale': 'Show active badge'},
                         {'source_step': 2, 'step_indices': [2, 3, 4], 'rationale': 'Remove only from active badges'}]}
        plan = {'schema_version': 6, 'cases': [case]}
        doc['content']['requirements'][0]['scenarios'] = [{'kind': 'normal', 'steps': ['Show Amber badge in active badges.', 'Click Dismiss.'],
            'expected': 'Remove Amber badge from active badges. The archived badge stays visible.'}]
    elif variant.startswith('inventory-table-'):
        source['static/index.html'] = '''<!doctype html><html><body>
<table><thead><tr><th>Stock code</th></tr></thead><tbody><tr><td>W-42</td></tr></tbody></table>
<button id="clear">Clear stock</button><script src="/static/js/main.js"></script></body></html>'''
        effect = {'inventory-table-empty': "table.tBodies[0].replaceChildren()",
                  'inventory-table-retained': "table.tBodies[0].rows[0].cells[0].textContent='W-43'",
                  'inventory-table-missing': "table.remove()",
                  'inventory-table-ambiguous': "table.after(table.cloneNode(true))"}[variant]
        js = f"document.querySelector('#clear').onclick=()=>{{const table=document.querySelector('table');{effect};}};"
        scenario = {'kind':'normal','steps':['Click Clear stock'],'expected':'The inventory table is empty.'}
        doc['content']['requirements'][0]['scenarios'] = [scenario]
        region = {'by':'role','value':'table'}
        rows = {'op':'expect','target':{'by':'role','value':'row'},'within':region,
                'has':{'by':'role','value':'cell'},'property':'count','value':0}
        cases = [{'id':'REQ-001:1','steps':[{**rows,'value':1},
                  {'op':'click','target':{'by':'role','value':'button','name':'Clear stock'}},rows],
                  'coverage':[{'source_step':1,'step_indices':[1,2,3],'rationale':'Observe only data rows'}]}]
        plan = {'schema_version':6,'cases':cases}
    elif variant in ('empty-collection', 'retained-collection', 'missing-collection'):
        source['static/index.html'] = '''<!doctype html><html><body>
<ul id="active"><li>Review needed <button>Read</button></li></ul>
<table aria-label="Receipt history"><tbody><tr><td>Private record</td></tr></tbody></table>
<button id="clear">Clear</button><script src="/static/js/main.js"></script></body></html>'''
        effect = {'empty-collection': "list.innerHTML='<li>No new notices</li>'",
                  'retained-collection': "list.append(document.createElement('li'))",
                  'missing-collection': 'list.remove()'}[variant]
        js = f"document.querySelector('#clear').onclick=()=>{{const list=document.querySelector('#active');{effect};}};"
        rows = {'op': 'expect', 'target': {'by': 'role', 'value': 'listitem'}, 'property': 'count',
                'within': {'by': 'role', 'value': 'list'},
                'has': {'by': 'role', 'value': 'button', 'name': 'Read'}}
        case = {'id':'REQ-001:1', 'steps':[{**rows,'value':1},
            {'op':'click','target':{'by':'role','value':'button','name':'Clear'}},{**rows,'value':0}],
            'coverage':[{'source_step':1,'step_indices':[1,2,3],'rationale':'Observe the record count before and after clearing'}]}
        plan={'schema_version':6,'cases':[case]}
        requirement=doc['content']['requirements'][0]
        requirement['description']='Each row has a button labelled Read.'
        requirement['scenarios']=[{'kind':'normal','steps':['Clear the active notices.'],'expected':'The list is empty.'}]
    elif variant in ('exact-message-shown', 'exact-message-missing'):
        plan['cases'][1]['steps'][3] = {'op': 'expect', 'target': {'by': 'text', 'value': 'Invalid amount'},
                                      'property': 'visible', 'value': True}
        if variant == 'exact-message-missing':
            js = js.replace("error.textContent='Invalid amount';", "error.textContent='';")
    elif variant=='bad-validation':js=js.replace('if(!valid(amount.value))','if(false)')
    elif variant=='console':js+='\nsetTimeout(()=>{throw new Error("Synthetic app error")},0);'
    elif variant=='external':js+='\nfetch("http://198.51.100.9/should-not-leave").catch(()=>{});'
    elif variant=='missing-control':source['static/index.html']=source['static/index.html'].replace('>Reset</button>','>Gone</button>')
    elif variant!='fixed':raise ValueError('Unknown internal defect variant')
    source['static/js/main.js']=js
    return bundle(doc,plan,source,implementation)


def bundle(doc,plan,source,implementation):
    doc.update(document_id=str(uuid4()),version=1)
    plan=verification_plan.validate(plan,doc,implementation)
    return {'generation':{'id':str(uuid4()),'status':'completed','files':source,'implementation':implementation,
            'document':doc,'document_id':doc['document_id'],'document_version':doc['version'],
            'files_sha256':{n:hashlib.sha256(t.encode()).hexdigest() for n,t in source.items()}},
        'plan':plan,'plan_sha256':verification_plan.digest(plan),'attempt_id':str(uuid4()),'session_id':str(uuid4())}


if __name__=='__main__':print(json.dumps(manifest(sys.argv[1],sys.argv[2]),ensure_ascii=False))
