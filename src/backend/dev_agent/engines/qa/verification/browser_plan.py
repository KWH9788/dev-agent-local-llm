"""Bounded UI operations and server-side comparison of observed browser state."""
import base64
import copy
import hashlib
import json
import math
import re
from typing import Annotated, Literal, get_args

from pydantic import Field, field_validator, model_validator
from dev_agent.engines.qa.verification.browser_obligations import storage_setup
from dev_agent.engines.qa.verification.verification_plan import Strict, Step as HttpStep, digest, scenarios, required_lengths, materialize_body


class RoleTarget(Strict):
    by: Literal['role']
    # Public role vocabulary of the pinned Playwright get_by_role API.
    value: Literal['alert','alertdialog','application','article','banner','blockquote','cell',
        'columnheader','combobox','complementary','contentinfo','definition','dialog','directory','document',
        'feed','figure','form','grid','gridcell','group','heading','img','link','list','listbox','listitem','log',
        'main','marquee','math','menu','menubar','menuitem','meter','navigation',
        'note','option','progressbar','radiogroup','region','row','rowgroup','rowheader','scrollbar','search',
        'searchbox','separator','slider','spinbutton','status','tab','table','tablist','tabpanel','term',
        'textbox','time','timer','toolbar','tooltip','tree','treegrid','treeitem']
    name: str | None = Field(default=None,min_length=1,max_length=500)


class ButtonTarget(Strict):
    by: Literal['role']
    value: Literal['button']
    name: str = Field(min_length=1,max_length=500)
    bind: Literal['initial'] | None = None


CheckableRole = Literal['checkbox','radio','switch','menuitemcheckbox','menuitemradio']


class CheckableTarget(Strict):
    by: Literal['role']
    value: CheckableRole
    name: str | None = Field(default=None,min_length=1,max_length=500)
    checked: bool | None = None


class UnnamedTarget(Strict):
    by: Literal['role']
    # ARIA name-prohibited roles, including the none alias of presentation.
    value: Literal['caption','code','deletion','emphasis','generic','insertion','none','paragraph',
                   'presentation','strong','subscript','superscript']


class TextTarget(Strict):
    by: Literal['label','text']
    value: str = Field(min_length=1,max_length=500)


class EditableInput(Strict):
    by: Literal['input']
    value: Literal['editable']


Target=RoleTarget | ButtonTarget | CheckableTarget | UnnamedTarget | TextTarget
INPUT_ROLES={'textbox','spinbutton','searchbox','combobox','listbox'}
NAMEABLE_CONTROLS=INPUT_ROLES | set(get_args(CheckableRole))
STRING_PROPERTIES={'text','value','accessible_name'}


def compatible(target,roles):
    return target.by!='role' or target.value in roles


class ScopedStep(Strict):
    target: Target
    within: RoleTarget | None = None

    @model_validator(mode='after')
    def current_scope(self):
        if self.within is not None and isinstance(self.target, ButtonTarget) and self.target.bind == 'initial':
            raise ValueError('Scoped steps require current target lookup')
        return self


class Click(ScopedStep):
    op: Literal['click','check','uncheck']
    target: Target

    @model_validator(mode='after')
    def control_type(self):
        if self.op!='click' and not isinstance(self.target,CheckableTarget):
            raise ValueError('Check/uncheck requires a checkable control, not an ordinary button')
        return self


class TextSample(Strict):
    sample_text: int = Field(ge=1,le=9999,alias='$sample_text')


class Fill(ScopedStep):
    op: Literal['fill']
    target: Target | EditableInput
    value: str | TextSample

    @model_validator(mode='after')
    def control_type(self):
        if not compatible(self.target,INPUT_ROLES-{'listbox'}):raise ValueError('Fill requires a text input control')
        return self


class Select(ScopedStep):
    op: Literal['select']
    target: Target
    value: str = Field(max_length=8192)

    @model_validator(mode='after')
    def control_type(self):
        if not compatible(self.target,{'combobox','listbox'}):raise ValueError('Select requires a select control')
        return self


class Press(ScopedStep):
    op: Literal['press']
    target: Target | EditableInput
    value: Literal['Enter','Space','Tab','Escape','ArrowUp','ArrowDown','ArrowLeft','ArrowRight']


class TextFragmentTarget(Strict):
    by: Literal['text_fragment']
    value: str = Field(min_length=1,max_length=500)

    @field_validator('value')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('A screen text fragment cannot be blank')
        return value


class Expect(ScopedStep):
    op: Literal['expect']
    target: Target | TextFragmentTarget | EditableInput
    property: Literal['text','value','visible','enabled','checked','count','present','accessible_name']
    value: str | bool | int
    has: RoleTarget | ButtonTarget | None = None

    @model_validator(mode='after')
    def expected_type(self):
        if isinstance(self.target, TextFragmentTarget) and (self.property != 'visible' or self.value is not True):
            raise ValueError('Screen text fragments require a positive visibility observation')
        expected_type=str if self.property in STRING_PROPERTIES else int if self.property=='count' else bool
        if type(self.value) is not expected_type or (isinstance(self.value,str) and len(self.value)>8192):
            raise ValueError('Expected value must match the observed property type')
        if self.property=='count' and not 0<=self.value<=1000:
            raise ValueError('Count is outside the observation limit')
        if self.property == 'present' and (not isinstance(self.target, ButtonTarget) or self.target.bind is not None):
            raise ValueError('Button presence requires a current named button')
        if isinstance(self.target, EditableInput) and self.property not in ('accessible_name','visible','value','enabled'):
            raise ValueError('Editable inputs support name, value, visibility and enabled observations')
        if self.property == 'accessible_name' and not isinstance(self.target, EditableInput) and (
                not isinstance(self.target, (RoleTarget, CheckableTarget))
                or self.target.value not in NAMEABLE_CONTROLS or self.target.name is not None):
            raise ValueError('Accessible name requires a control role without a name filter')
        if self.property=='checked' and not isinstance(self.target,CheckableTarget):
            raise ValueError('Checked is only for checkable controls; ordinary button labels are text, not checked state')
        if self.property=='value' and not compatible(self.target,INPUT_ROLES):
            raise ValueError('Value is only for input/select controls; displayed output uses text')
        if self.has is not None and (self.property != 'count' or self.within is None
                or not isinstance(self.target, RoleTarget) or self.target.value not in ('listitem', 'row', 'option')
                or isinstance(self.has, ButtonTarget) and self.has.bind is not None):
            raise ValueError('A descendant filter requires a scoped count of collection items')
        return self


class Http(Strict):
    op: Literal['http']
    request: HttpStep


class Reload(Strict):
    op: Literal['reload']


class StorageAction(Strict):
    op: Literal['corrupt_storage','block_storage_writes']


class PublicDataFixture(Strict):
    op: Literal['public_data_fixture']
    fixture: int = Field(ge=1,le=20)
    query: dict[str,Annotated[str,Field(max_length=256)]] = Field(min_length=1,max_length=12)
    status: Literal[200,400,502,504]
    body: str = Field(max_length=8192)
    hold: bool


class PublicDataAction(Strict):
    op: Literal['public_data_observe','public_data_release']
    fixture: int = Field(ge=1,le=20)


STORAGE_ACTIONS=frozenset(('corrupt_storage','block_storage_writes'))
PUBLIC_DATA_ACTIONS=frozenset(('public_data_fixture','public_data_observe','public_data_release'))
PAGE_ACTIONS=STORAGE_ACTIONS|PUBLIC_DATA_ACTIONS|{'reload'}
Operation=Annotated[Click | Fill | Select | Press | Expect | Http | Reload | StorageAction |
                    PublicDataFixture | PublicDataAction,Field(discriminator='op')]


class Coverage(Strict):
    source_step: int = Field(ge=1)
    step_indices: list[Annotated[int,Field(ge=1,le=40)]] = Field(min_length=1,max_length=40)
    rationale: str = Field(min_length=1,max_length=2000)


class Case(Strict):
    id: str
    steps: list[Operation] = Field(min_length=1,max_length=40)
    coverage: list[Coverage] = Field(min_length=1,max_length=100)
    access: Literal['public','restricted'] | None = None


class Plan(Strict):
    schema_version: Literal[5,6]
    cases: list[Case] = Field(min_length=1,max_length=200)


def case_dict(payload):
    value=Case.model_validate(payload).model_dump(by_alias=True)
    if value['access'] is None:value.pop('access')
    for step in value['steps']:
        if 'target' in step and step['target'].get('name') is None:step['target'].pop('name',None)
        if 'target' in step and step['target'].get('checked') is None:step['target'].pop('checked',None)
        if 'target' in step and step['target'].get('bind') is None:step['target'].pop('bind',None)
        if step.get('within') is None:step.pop('within',None)
        elif step['within'].get('name') is None:step['within'].pop('name',None)
        if step.get('has') is None:step.pop('has',None)
        else:step['has']={key:value for key,value in step['has'].items() if value is not None}
    return value


def concrete(case):
    value=copy.deepcopy(case)
    for step in value['steps']:
        if step['op']=='fill':step['value']=materialize_body(step['value'])
        if step['op']=='http':step['request']=materialize_body(step['request'])
    return value


def validate_public_data(steps, transport, *, require_screen=False):
    fixtures, observed, released = {}, set(), set()
    last_browser_action = last_response = -1
    for index,step in enumerate(steps):
        op = step['op']
        if op in ('click','check','uncheck','fill','select','press','reload'):
            last_browser_action = index
        if op not in PUBLIC_DATA_ACTIONS:
            continue
        if not transport or transport.get('method') != 'GET':
            raise ValueError('Public data browser checks require a fixed GET transport')
        identifier = step['fixture']
        if op == 'public_data_fixture':
            if identifier in fixtures or set(step['query']) != set(transport['query']):
                raise ValueError('Public data fixtures require unique IDs and the transport query fields')
            if step['hold'] and any(f['hold'] and i not in released for i,f in fixtures.items()):
                raise ValueError('Public data scenarios support one outstanding held response')
            fixtures[identifier] = {**step,'index':index}
        elif op == 'public_data_observe':
            if identifier not in fixtures or identifier in observed:
                raise ValueError('Observe a registered public data fixture once')
            if require_screen and last_browser_action <= fixtures[identifier]['index']:
                raise ValueError('Exercise the browser lookup after registering its fixture')
            observed.add(identifier)
            last_response = index
        else:
            if identifier not in observed or not fixtures[identifier]['hold'] or identifier in released:
                raise ValueError('Release an observed held public data fixture once')
            released.add(identifier)
            last_response = index
    if set(fixtures) != observed or {i for i,step in fixtures.items() if step['hold']} != released:
        raise ValueError('Every fixture must be observed and every held response released')
    if require_screen and fixtures and not any(step['op']=='expect' for step in steps[last_response+1:]):
        raise ValueError('Check the browser screen after observing the public data response')
    return bool(fixtures)


def validate(payload,document,allow_storage=False,public_data=None,require_public_data=False):
    plan=Plan.model_validate(payload).model_dump(by_alias=True)
    plan['cases']=[case_dict(case) for case in plan['cases']]
    source=scenarios(document)
    ids=[case['id'] for case in plan['cases']]
    if len(ids)!=len(set(ids)) or set(ids)!=set(source):
        raise ValueError('Every approved scenario must appear exactly once')
    if sum(len(c['steps']) for c in plan['cases'])>300 or len(json.dumps(plan))>200000:
        raise ValueError('Browser plan exceeds the execution limit')
    checked_public = set()
    for case in plan['cases']:
        requirement_id = source[case['id']]['requirement_id']
        transport = public_data if public_data and requirement_id in public_data['requirement_ids'] else None
        if validate_public_data(case['steps'], transport, require_screen=require_public_data):
            checked_public.add(requirement_id)
            if require_public_data and not source[case['id']].get('http_checks') and any(
                    step['op']=='http' and step['request']['path'].split('?',1)[0]==transport['path']
                    for step in case['steps']):
                raise ValueError('Use the browser fixture to exercise public data instead of a separate HTTP check')
        if plan['schema_version']==5 and any(s.get('target',{}).get('bind') for s in case['steps']):
            raise ValueError('Initial button binding requires browser plan version 6')
        if plan['schema_version']==5 and any(s['op'] in PAGE_ACTIONS or 'within' in s
                                            or s.get('target',{}).get('by')=='text_fragment'
                                            or s.get('property')=='accessible_name' for s in case['steps']):
            raise ValueError('Page operations, scoped observations and accessible names require browser plan version 6')
        if not allow_storage and any(step['op'] in STORAGE_ACTIONS for step in case['steps']):
            raise ValueError('Storage setup requires a browser localStorage generation')
        for index,step in enumerate(case['steps']):
            if step['op']=='corrupt_storage' and (index+1==len(case['steps']) or case['steps'][index+1]['op']!='reload'):
                raise ValueError('Storage corruption must be followed by reload')
        if plan['schema_version']==6:
            for step in case['steps']:
                if (step['op']=='expect' and step['property']=='text' and step['target']['by']=='text'
                        and ' '.join(step['target']['value'].split())!=' '.join(step['value'].split())):
                    raise ValueError('Exact text target must match expected text; use role/label or initial button binding for changing text')
        scenario=source[case['id']]
        coverage=case['coverage']
        if [c['source_step'] for c in coverage]!=list(range(1,len(scenario['steps'])+1)):
            raise ValueError('Every approved source step needs ordered browser references')
        for entry in coverage:
            indices=entry['step_indices']
            if (not entry['rationale'].strip() or len(set(indices))!=len(indices)
                    or any(i<1 or i>len(case['steps']) for i in indices)
                    or not any(case['steps'][i-1]['op'] in ('expect','http') for i in indices)):
                raise ValueError('Each source step needs executed observations, not only actions')
            if allow_storage:
                source_step = entry['source_step']
                setup = storage_setup(scenario['steps'][source_step-1])
                if setup and case['steps'][min(indices)-1]['op'] != setup:
                    raise ValueError(f'Approved procedure {source_step} must start with browser setup {setup}')
        if not any(step['op']=='expect' for step in case['steps']):
            raise ValueError('A browser case must observe actual UI state')
        approved=[check['request'] for check in scenario.get('http_checks',[])]
        if approved and digest([s['request'] for s in case['steps'] if s['op']=='http'])!=digest(approved):
            raise ValueError('Every approved HTTP check must remain unchanged and ordered')
        lengths={len(s['value']) for s in concrete(case)['steps'] if s['op']=='fill'}
        if not set(required_lengths(scenario)).issubset(lengths):
            raise ValueError('Approved input length samples are missing')
        if scenario['kind']=='permission':
            if 'access' not in case:
                raise ValueError('Permission cases must distinguish public access and API denial')
            denials=[s for s in case['steps'] if s['op']=='http' and s['request']['expected']['status'] in (401,403,404)]
            approved={int(v) for v in re.findall(r'(?:HTTP|status(?:\s+code)?|상태\s*코드)\s*[:=]?\s*(401|403|404)(?!\d)',scenario['expected'],re.I)}
            if case['access']=='restricted' and (not denials or (approved and any(s['request']['expected']['status'] not in approved for s in denials))):
                raise ValueError('Restricted permission requires an approved direct API denial')
            if case['access']=='public' and (approved or any(s['op']=='http' and any(h.lower() in ('authorization','x-api-key','cookie') for h in s['request']['headers']) for s in case['steps'])):
                raise ValueError('Public access must be exercised without credentials or approved denial')
        elif 'access' in case:
            raise ValueError('Access classification belongs to permission cases only')
    if require_public_data and public_data and not set(public_data['requirement_ids']) <= checked_public:
        raise ValueError('Every public data requirement needs an observed browser request')
    return plan


def screenshot(value):
    if not isinstance(value,dict) or set(value)!={'sha256','png_base64'} or not isinstance(value['png_base64'],str) or len(value['png_base64'])>270000:
        raise ValueError('Missing bounded browser screenshot')
    try:raw=base64.b64decode(value['png_base64'],validate=True)
    except ValueError:raise ValueError('Invalid screenshot encoding') from None
    if not raw.startswith(b'\x89PNG\r\n\x1a\n') or len(raw)>200000 or hashlib.sha256(raw).hexdigest()!=value['sha256']:
        raise ValueError('Screenshot bytes do not match the evidence hash')


def confirmed_mismatches(case, steps, result):
    """Link an absent or disabled target to the blocked action in its approved procedure."""
    findings = []
    incomplete = set(result['incomplete_steps'])
    procedure = {index: entry['source_step'] for entry in case['coverage'] for index in entry['step_indices']}
    for index in result['mismatch_steps']:
        check = steps[index - 1]
        response = result['responses'][index - 1]
        finding = {'step': index, 'check': check, **response}
        if check['op'] == 'expect' and check['value'] is True and (
                (check['property'] in ('present', 'visible') and response['count'] == 0)
                or (check['property'] == 'enabled' and response['count'] == 1 and response['actual'] is False)):
            skipped = ('expect', 'fill') if check['target'].get('value') == 'button' else ('expect',)
            following = next(((i, step) for i, step in enumerate(steps[index:], index + 1)
                              if step['op'] not in skipped), None)
            if following:
                number, action = following
                if (number in incomplete and procedure.get(index) is not None
                        and procedure[index] == procedure.get(number)
                        and action['op'] in ('click', 'fill', 'press', 'select', 'check', 'uncheck')
                        and action['target'] == check['target'] and action.get('within') == check.get('within')
                        and not check.get('has') and (check['property'] != 'enabled' or action['op'] == 'click')):
                    finding['blocked_interaction'] = {'step': number, 'operation': action}
        findings.append(finding)
    return findings


def verified_checkpoints(steps, result):
    """Keep recent successful screen observations before the first confirmed failure."""
    first_failure = min(result['mismatch_steps'])
    incomplete = set(result['incomplete_steps'])
    checkpoints = []
    for index, (step, response) in enumerate(zip(steps[:first_failure-1], result['responses']), 1):
        if step['op']=='expect' and index not in incomplete and not response['error']:
            checkpoints.append({'step':index,'check':step,'actual':response['actual']})
    return checkpoints[-4:]


def evaluate(plan,evidence):
    from dev_agent.engines.qa.verification import verification_plan
    if not isinstance(evidence,dict) or set(evidence)!={'cases'} or not isinstance(evidence['cases'],list) or len(evidence['cases'])!=len(plan['cases']):
        raise ValueError('Unexecuted browser scenarios cannot pass')
    results=[]
    for case,row in zip(plan['cases'],evidence['cases']):
        if not isinstance(row,dict) or set(row)!={'id','responses','console_errors','screenshot'} or row['id']!=case['id']:
            raise ValueError('Browser evidence scenario mismatch')
        screenshot(row['screenshot'])
        errors=row['console_errors']
        if not isinstance(errors,list) or len(errors)>30 or any(not isinstance(e,str) or len(e)>1000 for e in errors):
            raise ValueError('Invalid browser console observations')
        if not isinstance(row['responses'],list) or len(row['responses'])!=len(case['steps']):
            raise ValueError('Unexecuted browser operations cannot pass')
        matches=[];incomplete_steps=[];mismatch_steps=[];action_incomplete=False
        for index,(step,actual) in enumerate(zip(concrete(case)['steps'],row['responses']),1):
            if (not isinstance(actual,dict) or set(actual)!={'op','actual','error','count','box'} or actual['op']!=step['op']
                    or not isinstance(actual['error'],str) or len(actual['error'])>1000
                    or len(json.dumps(actual))>70000
                    or (actual['count'] is not None and (type(actual['count']) is not int or not 0<=actual['count']<=1000))):
                raise ValueError('Invalid browser operation observation')
            box=actual['box']
            if box is not None and (not isinstance(box,dict) or set(box)!={'x','y','width','height'}
                    or any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1000000 for v in box.values())):
                raise ValueError('Invalid observed target position')
            match=not actual['error']
            visible_box=box is not None and box['width']>0 and box['height']>0
            if step['op'] in PAGE_ACTIONS:
                if actual['count'] is not None or box is not None:
                    raise ValueError('Page operations cannot report element coordinates')
                observed=actual['actual']
                if step['op']=='reload':
                    match=match and type(observed) is int and 200<=observed<300
                elif step['op']=='corrupt_storage':
                    match=match and type(observed) is int and 1<=observed<=1000
                elif step['op']=='public_data_observe':
                    if actual['error'] and observed is None:
                        match=False
                    elif (not isinstance(observed,dict) or set(observed)!={'matched','requests'}
                            or type(observed['matched']) is not bool or not isinstance(observed['requests'],list)
                            or len(observed['requests'])>30
                            or any(not isinstance(url,str) or len(url)>300 for url in observed['requests'])):
                        raise ValueError('Invalid observed public data requests')
                    else:
                        match=match and observed['matched']
                else:
                    match=match and observed is None
            elif step['op']=='http':
                http_plan={'schema_version':1,'cases':[{'id':case['id'],'steps':[step['request']]}]}
                http_evidence={'cases':[{'id':case['id'],'responses':[actual['actual']]}]}
                match=match and verification_plan.evaluate(http_plan,http_evidence)[0]['passed']
            elif step['op']=='expect':
                expected=step['value'];observed=actual['actual']
                if step['property']=='text' and isinstance(observed,str):
                    observed=' '.join(observed.split());expected=' '.join(expected.split())
                match=match and type(observed) is type(expected) and observed==expected
                match=match and (actual['count']==1 or step['property'] in ('count','visible','present'))
                needs_visible=(step['property'] in ('value','enabled','checked','accessible_name')
                               or (step['property']=='text' and bool(expected))
                               or (step['property']=='visible' and expected))
                if needs_visible:
                    match=match and visible_box
            else:
                if actual['actual'] is not None:raise ValueError('Actions cannot submit a pass/fail claim')
                match=match and actual['count']==1 and visible_box
            incomplete=action_incomplete
            if step['op']=='expect':
                # A value mismatch is different from an unreadable/ambiguous target.
                prop=step['property'];observed=actual['actual']
                value_type=str if prop in STRING_PROPERTIES else int if prop=='count' else bool
                readable=type(observed) is value_type
                if prop=='count':readable=readable and observed==actual['count']
                elif prop=='present':
                    readable = readable and actual['count'] is not None and observed == (actual['count'] > 0)
                else:
                    absent = prop=='visible' and actual['count']==0 and observed is False and box is None
                    text_absent = (absent and step['target']['by'] in ('text','text_fragment') and not errors
                                         and actual['error']=='Observation timeout: visible')
                    readable = readable and (actual['count']==1 or text_absent
                                             or (absent and step['value'] is False))
                if prop in ('value','enabled','checked','accessible_name') or (prop=='text' and observed) or (prop=='visible' and observed is True):
                    readable=readable and visible_box
                error=actual['error']
                mismatch_timeout=error=='Observation timeout: '+prop and observed!=step['value']
                incomplete=incomplete or not readable or bool(error and not mismatch_timeout)
            elif step['op']=='public_data_observe':
                incomplete=incomplete or bool(actual['error'])
            elif step['op']!='http' or actual['error']:
                action_incomplete=action_incomplete or not match
                incomplete=incomplete or action_incomplete
            if incomplete:
                incomplete_steps.append(index)
            elif not match and (step['op'] in ('expect','public_data_observe')
                                or (step['op']=='http' and not actual['error'])):
                mismatch_steps.append(index)
            match=match and not incomplete
            matches.append(match)
        results.append({'id':case['id'],'passed':all(matches) and not errors,'responses':row['responses'],
                        'console_errors':errors,'screenshot':row['screenshot'],'incomplete_steps':incomplete_steps,
                        'mismatch_steps':mismatch_steps})
    return results
