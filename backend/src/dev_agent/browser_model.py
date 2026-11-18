"""Plan and review browser checks from approval, without implementation source or tests."""
import copy
import json

from dev_agent import browser_plan, code_model, model, verification_plan

PROMPT='''당신은 독립 UI 검증 에이전트다. 입력 document는 승인 문서이며 구현 소스·생성 테스트는 없다.
이번 scenario_id/scenario 하나를 실제 브라우저로 확인할 case JSON을 작성한다.
앱은 시나리오마다 새로 기동하고 인증 정보 없는 새 Chromium 문맥에서 /를 연다.
승인된 UI 언어·표시명·업무 규칙·기대값을 바꾸거나 추측하지 않는다.
target은 by=role/label/text, value=역할 또는 라벨/텍스트다. role에는 선택적으로 name을 붙인다.
checkbox/radio/switch 역할은 checked 불리언 필터를 지원한다. 그룹의 선택 상태는 이 필터와 count로
실제 조건에 맞는 전체 대상을 관측할 수 있다. 특정 선택지 수를 추측하거나 검사 조건을 생략하지 않는다.
role/text/name은 exact 이름으로 찾는다. 같은 대상을 여럿 찾는 조작은 실패하므로 의미가 명확한 대상을 고른다.
승인본이 접근 가능한 이름만 지정하고 HTML 역할을 지정하지 않았다면 by=label로 찾는다.
문단·generic 등 이름을 가질 수 없는 구조 역할에는 name을 붙이지 않는다. DOM 태그·역할을 추측하지 않는다.
op는 click/check/uncheck(target), fill/select/press(target,value), expect(target,property,value),
http(request)만 허용한다. 임의 JS·CSS 선택자·셸·외부 URL은 실행할 수 없다.
expect property는 text/value/visible/enabled/checked/count다. text/value의 값은 문자열,
visible/enabled/checked는 불리언, count는 정수다. text는 표시 텍스트 전체를 공백 정규화해 비교한다.
fill의 value는 문자열 또는 {"$sample_text":승인된 글자수}다. 길이 표본을 직접 세지 않는다.
click만 하고 기능을 확인했다고 하지 않는다. 초기 상태·각 조작 뒤 결과·오류 뒤 상태 보존·초기화를
승인된 steps와 expected에서 빠짐없이 expect로 확인한다. 정상 상태가 기대값의 근거는 아니다.
한 절차 안에 여러 입력·결과 조건이 있으면 모두 별도로 실행·관측한다.
procedures는 승인 steps마다 source_step(1부터), operations, observations, rationale 블록을 작성한다.
operations는 순서대로 실행할 조작/관측이며 observations는 해당 승인 절차 끝에서 확인할 expect/http다.
observations에는 실제 기대 관측이 최소1개 필요하다. 중간 조작 직후의 관측도 operations에 넣을 수 있다.
절차 사이의 상태는 유지된다. 실행기는 블록을 순서대로 펼치고 실제 실행 순번은 시스템이 계산한다.
번호만 되풀이하지 말고 각 절차의 모든 조건을 실제 입력·조작·관측으로 작성한다.
권한 시나리오에만 access를 public 또는 restricted로 넣는다. public은 승인상 로그인/키 없는
사용이 허용된 경우이며 새 비인증 브라우저에서 실제 기능을 조작·관측한다.
restricted는 UI 숨김만으로 대체하지 않고 http의 직접 API 요청에 승인된 401/403/404 기대값을 포함한다.
http request 형식은 method,path,headers,body,expected(status,content_type,format,body)다.
HTTP 주소는 고정 loopback이고 /로 시작하는 path만 사용한다. 계정·키·응답을 임의로 만들지 않는다.
필요한 기술 정보가 부족하거나 현재 형식으로 검사할 수 없으면 {"error":"부족한 정보와 영향"}을 반환한다.
한 case의 모든 procedures 안 operations와 observations의 항목 수 합계는 최대40개다.
각 블록마다40개가 아니라 case 전체40개이며 중복 관측을 피하되 승인 조건을 생략하지 않는다.
전체 조작/관측 최대300개다. 판정을 선언하지 말고 JSON만 출력한다.
previous_proposal이 있으면 지적한 오류만 승인 기준에 맞춰 보완한다.
'''

REVIEW='''당신은 독립 UI 검사 계획의 내용 검토자다. 승인 document와 단일 scenario/case만 받는다.
구현 소스·생성 테스트·실제 실행 결과는 받지 않는다. 승인 절차와 기대값의 모든 조건이 실제 입력,
조작 뒤 expect/http의 값·순서·관측으로 확인되는지 검토한다. 잘못된 값·누락·임의 추가를 지적한다.
역할/라벨/표시명은 승인본과 맞아야 한다. 명세에 없는 복잡한 화면 구조나 선택자를 추측하지 않는다.
번호·coverage rationale만으로 승인하지 않는다. 복합 조건, 오류 후 데이터 유지, 초기화도 대조한다.
permission의 public/restricted가 승인된 역할·권한과 맞는지 확인한다. 제한된 API는 직접 거부 검사가
필요하고 공개 UI는 인증 없이 실제 사용해야 한다. 승인을 낮춰 public으로 분류하면 문제다.
{$sample_text:정수}는 실행기가 정확한 길이 문자열로 만든다. 표본 필드·길이·기대 결과를 대조한다.
문제가 없을 때만 {"issues":[]}를 반환하고 나머지는 구체적 issues 문자열 목록으로 반환한다.
'''


def generate(document):
    cases=[]
    schema=browser_plan.Case.model_json_schema()
    definitions=schema.pop('$defs')
    expected=definitions['Expect']
    variants=[]
    for properties,value_type in ((['text','value'],'string'),(['visible','enabled','checked'],'boolean'),(['count'],'integer')):
        variant=copy.deepcopy(expected)
        variant['properties']['property']={'type':'string','enum':properties}
        variant['properties']['value']={'type':value_type}
        if value_type=='string':variant['properties']['value']['maxLength']=8192
        if value_type=='integer':variant['properties']['value'].update(minimum=0,maximum=1000)
        variants.append(variant)
    definitions['Expect']={'anyOf':variants}
    error={'type':'object','properties':{'error':{'type':'string','minLength':1}},
           'required':['error'],'additionalProperties':False}
    review_schema={'type':'object','properties':{'issues':{'type':'array','maxItems':30,
        'items':{'type':'string','minLength':1,'maxLength':2000}}},'required':['issues'],'additionalProperties':False}
    try:
        for identifier,scenario in verification_plan.scenarios(document).items():
            entries=[]
            for i in range(1,len(scenario['steps'])+1):
                entries.append({'type':'object','properties':{
                    'source_step':{'type':'integer','const':i},
                    'rationale':{'type':'string','minLength':1,'maxLength':2000},
                    'operations':{'type':'array','maxItems':39,'items':schema['properties']['steps']['items']},
                    'observations':{'type':'array','minItems':1,'maxItems':40,
                        'items':{'anyOf':[{'$ref':'#/$defs/Expect'},{'$ref':'#/$defs/Http'}]}}},
                    'required':['source_step','rationale','operations','observations'],'additionalProperties':False})
            focused={'type':'object','properties':{'id':{'type':'string','const':identifier},
                'procedures':{'type':'array','minItems':len(entries),'maxItems':len(entries),
                              'prefixItems':entries,'items':False}},'required':['id','procedures'],'additionalProperties':False}
            if scenario['kind']=='permission':
                focused['required'].append('access')
                focused['properties']['access']={'type':'string','enum':['public','restricted']}
            output={'$defs':definitions,'anyOf':[focused,error]}
            feedback=None
            for attempt in range(2):
                answer=code_model.request_json(PROMPT,{'document':document,'scenario_id':identifier,
                    'scenario':scenario,'previous_proposal':feedback},schema=output)
                if set(answer)=={'error'} and isinstance(answer['error'],str):
                    raise model.ModelError('unsupported_browser_verification: '+answer['error'][:2000])
                try:
                    case=compile_case(answer,identifier,scenario)
                    partial={'content':{'requirements':[{'id':scenario['requirement_id'],'scenarios':[scenario]}]}}
                    browser_plan.validate({'schema_version':5,'cases':[{**case,'id':scenario['requirement_id']+':1'}]},partial)
                    review=code_model.request_json(REVIEW,{'document':document,'scenario_id':identifier,
                        'scenario':scenario,'case':case},schema=review_schema)
                    if (set(review)!={'issues'} or not isinstance(review['issues'],list) or len(review['issues'])>30
                            or any(not isinstance(i,str) or not i.strip() or len(i)>2000 for i in review['issues'])):
                        raise ValueError('Invalid browser content review')
                    if review['issues']:raise ValueError('Content review: '+json.dumps(review['issues'],ensure_ascii=False))
                except ValueError as error:
                    if attempt==1:raise
                    feedback={'case':answer,'error':str(error)[:4000]}
                    continue
                cases.append(case)
                break
        return browser_plan.validate({'schema_version':5,'cases':cases},document)
    except ValueError as error:
        raise model.ModelError('invalid_browser_plan: '+str(error)[:2000]) from None


def compile_case(proposal,identifier,scenario):
    """Flatten model-authored operations, without inventing targets, inputs or expected outcomes."""
    keys={'id','procedures'} | ({'access'} if scenario['kind']=='permission' else set())
    if set(proposal)!=keys or proposal['id']!=identifier:
        raise ValueError('Browser proposal fields or scenario reference mismatch')
    blocks=proposal['procedures']
    if not isinstance(blocks,list) or len(blocks)!=len(scenario['steps']):
        raise ValueError('Every approved procedure needs an operation/observation block')
    steps=[];coverage=[]
    for index,block in enumerate(blocks,1):
        if (not isinstance(block,dict) or set(block)!={'source_step','rationale','operations','observations'}
                or type(block['source_step']) is not int or block['source_step']!=index
                or not isinstance(block['rationale'],str) or not block['rationale'].strip()
                or not isinstance(block['operations'],list) or not isinstance(block['observations'],list)
                or not block['observations'] or any(not isinstance(s,dict) or s.get('op') not in ('expect','http') for s in block['observations'])):
            raise ValueError('Each ordered procedure needs actual observations and a rationale')
        start=len(steps)+1
        steps.extend(block['operations']+block['observations'])
        coverage.append({'source_step':index,'step_indices':list(range(start,len(steps)+1)), 'rationale':block['rationale']})
    case={'id':identifier,'steps':steps,'coverage':coverage}
    if 'access' in proposal:case['access']=proposal['access']
    if len(steps)>40:
        raise ValueError(f'Proposal has {len(steps)} operations+observations; case maximum is 40. Preserve every approved condition, remove redundant operations, or report unsupported.')
    return browser_plan.case_dict(case)
