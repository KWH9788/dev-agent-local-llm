"""Independent verifier context contains the approval, never implementation chat or tests."""

import copy
import json
import re

from pydantic import ValidationError
from dev_agent.engines.development.generation import code_model
from dev_agent.platform.models import model
from dev_agent.engines.qa.verification import verification_plan

PROMPT = """당신은 독립 검증 에이전트다. 코드 작성자와 대화·지시를 공유하지 않는다.
입력은 고객이 승인한 문서뿐이다. 구현 소스나 생성 테스트를 기준으로 기대 결과를 정하지 않는다.
입력 document는 승인 문서이고 scenario_id와 scenario는 이번에 검사할 단 하나의 승인 시나리오다.
이번 시나리오의 steps를 모두 직접 HTTP 요청으로 검사할 case JSON 하나만 작성한다.
boundary_samples는 승인 시나리오의 글자 수 검사 표본이다. 본문의 해당 필드에 그대로 넣는다.
문자열을 직접 세거나 코드 표현식을 쓰지 않는다. 길이 표본은 text_samples로 배치한다.
Markdown 코드 블록이나 JSON 밖의 설명을 붙이지 않는다.
시나리오 ID는 요구사항ID:문서 내 시나리오 순번(1부터)이다. 각 시나리오를 정확히 한 번 포함한다.
각 case 실행 전 앱은 빈 상태로 새로 기동된다. case 안에서는 요청 순서대로 같은 앱을 사용한다.
주소는 127.0.0.1:8080으로 고정된다. path는 /로 시작하는 경로다. 리다이렉트는 따르지 않는다.
Host, Content-Length, Transfer-Encoding, Connection 헤더는 실행기가 관리하므로 작성하지 않는다.
승인된 상태 코드, Content-Type과 전체 응답 본문을 정확히 검사한다. body는 요청할 JSON 또는 null이다.
권한 case는 직접 API 요청과 401/403/404 거부 검사를 반드시 포함한다.
각 steps 항목은 사전 준비 요청을 포함해 expected를 갖는다. format은 json 또는 text다.
문서에 없는 경로·자격증명·기대 결과를 추측하거나 기준을 낮추지 않는다.
UI·외부 서비스·동적 ID 등 이 고정 HTTP 형식으로 검사할 수 없거나 명세가 불충분하면
{"error":"지원하지 못하는 시나리오와 필요한 도움"}만 출력한다. 통과 여부는 선언하지 않는다.
형식: {"id":"REQ-001:1","steps":[
{"method":"GET","path":"/items","headers":{"X-API-Key":"승인된 키"},"body":null,
"expected":{"status":200,"content_type":"application/json","format":"json","body":{"items":[]}}}]}
시나리오별 steps 최대 20개, case 최대 200개, 전체 요청 최대 300개다.
"""


def output_schema(document):
    schema = verification_plan.Plan.model_json_schema()
    ids = list(verification_plan.scenarios(document))
    schema["$defs"]["Case"]["properties"]["id"]["enum"] = ids
    schema["properties"]["cases"].update(minItems=len(ids), maxItems=len(ids))
    ordered = []
    for identifier, scenario in verification_plan.scenarios(document).items():
        case = copy.deepcopy(schema["$defs"]["Case"])
        case["properties"]["id"] = {"type": "string", "const": identifier}
        case["description"] = json.dumps(scenario, ensure_ascii=False)
        if scenario["kind"] == "permission":
            # The deployed grammar ignores `contains`; bounded tuple alternatives enforce a denial.
            denial = copy.deepcopy(schema["$defs"]["Step"])
            denial["properties"]["expected"] = copy.deepcopy(schema["$defs"]["Expected"])
            denial["properties"]["expected"]["properties"]["status"] = {"type": "integer", "enum": verification_plan.approved_denials(scenario)}
            limit = case["properties"]["steps"]["maxItems"]
            case["properties"]["steps"] = {"anyOf": [
                {"type": "array", "minItems": index + 1, "maxItems": limit,
                 "prefixItems": [{"$ref": "#/$defs/Step"}] * index + [denial],
                 "items": {"$ref": "#/$defs/Step"}} for index in range(limit)]}
        ordered.append(case)
    schema["properties"]["cases"].update(prefixItems=ordered, items=False)
    definitions = schema.pop("$defs")
    schema = {"$defs": definitions, "anyOf": [schema, {
        "type": "object", "properties": {"error": {"type": "string", "minLength": 1}},
        "required": ["error"], "additionalProperties": False}]}
    return schema


def generate(document, interface=None, audit=None, ui_interface=None, allow_storage=False, public_data=None):
    if interface in ('browser-ui','browser-static'):
        from dev_agent.engines.qa.verification import browser_model
        options={'public_data':public_data} if public_data else {}
        return browser_model.generate(document,audit=audit,ui_interface=ui_interface,allow_storage=allow_storage,
                                      interface=interface,**options)
    source = verification_plan.scenarios(document)
    if any(scenario.get("http_checks") for scenario in source.values()):
        plan = verification_plan.validate(verification_plan.approved_plan(document), document)
        for identifier, scenario in source.items():
            ids = [check["id"] for check in scenario["http_checks"]]
            schema = {"type": "object", "properties": {"check_ids": {"const": ids}},
                      "required": ["check_ids"], "additionalProperties": False}
            answer = code_model.verify_json(
                "승인된 HTTP 검사 목록을 순서대로 확인한다. check_ids에 모든 ID를 그대로 반환한다. 기준을 변경하지 않는다.",
                {"document": document, "scenario_id": identifier, "scenario": scenario}, schema=schema)
            if answer != {"check_ids": ids}:
                raise model.ModelError("invalid_verification_plan: approved check references changed")
        return plan
    schema = output_schema(document)
    cases = []
    try:
        for index, (identifier, scenario) in enumerate(source.items()):
            definition = copy.deepcopy(schema['anyOf'][0]['properties']['cases']['prefixItems'][index])
            definition['required'] = ['id', 'steps', 'coverage']
            definition['properties']['coverage'] = {'type':'array', 'minItems':len(scenario['steps']),
                'maxItems':len(scenario['steps']), 'items':{'$ref':'#/$defs/Coverage'}}
            focused = {'$defs':schema['$defs'], 'anyOf':[definition, schema['anyOf'][1]]}
            lengths = verification_plan.required_lengths(scenario)
            if lengths:
                definition['required'].append('text_samples')
                definition['properties']['text_samples'] = {
                    'type':'array','minItems':len(lengths),'maxItems':len(lengths),'items':False,
                    'prefixItems':[{'type':'object','properties':{
                        'length':{'type':'integer','const':length},
                        'request_index':{'type':'integer','minimum':1,'maximum':20},
                        'json_pointer':{'type':'string','minLength':1,'maxLength':2000}},
                        'required':['length','request_index','json_pointer'],'additionalProperties':False}
                        for length in lengths]}
            feedback = None
            for attempt in range(2):
                payload = code_model.verify_json(PROMPT + COVERAGE_PROMPT, {
                    'document':document, 'scenario_id':identifier, 'scenario':scenario,
                    'boundary_samples':{str(length):{'$sample_text':length}
                                        for length in verification_plan.required_lengths(scenario)},
                    'previous_proposal': feedback}, schema=focused)
                if set(payload) == {'error'} and isinstance(payload['error'],str):
                    raise model.ModelError('unsupported_verification: '+payload['error'][:2000])
                partial_document = copy.deepcopy(document)
                # Validate this case against the same immutable scenario, without changing its criteria.
                partial_document['content']['requirements'] = [
                    {'id':scenario['requirement_id'], 'scenarios':[scenario]}]
                try:
                    case = verification_plan.Case.model_validate(place_text_samples(payload, lengths)).model_dump()
                    check_case = {**case, 'id':scenario['requirement_id']+':1'}
                    if case['id'] != identifier:
                        raise ValueError('Verification scenario reference mismatch')
                    verification_plan.validate({'schema_version':4,'cases':[check_case]},partial_document)
                    review = review_case(document, identifier, scenario, case)
                    if review['issues']:
                        raise ValueError('Content review: '+json.dumps(review['issues'],ensure_ascii=False))
                except ValueError as error:
                    if attempt == 1:
                        raise
                    feedback = {'case':payload, 'error':str(error)[:4000]}
                    continue
                cases.append(case)
                break
        return verification_plan.validate({'schema_version':4,'cases':cases},document)
    except ValidationError as error:
        details = [{"location": item["loc"], "type": item["type"]}
                   for item in error.errors(include_input=False, include_url=False)]
        raise model.ModelError("invalid_verification_plan: " + json.dumps(details)[:2000]) from None
    except ValueError as error:
        raise model.ModelError("invalid_verification_plan: " + str(error)[:2000]) from None


COVERAGE_PROMPT = """
추가 계약: coverage에 승인 scenario.steps의 각 항목을 1부터 순서대로 정확히 한 번 기록한다.
source_step은 승인 절차 순번, request_indices는 그 절차를 실제로 검증하는 steps 요청 순번 목록(1부터),
rationale은 해당 요청의 입력과 기대 응답이 승인 절차와 expected를 검증하는 구체적 이유다.
한 절차 안의 여러 조건도 생략하지 않는다. 빈 입력과 경계 입력은 서로 다른 요청이 필요할 수 있다.
단순히 순번을 되풀이하거나 관련 없는 요청으로 모든 절차를 처리했다고 쓰지 않는다.
previous_proposal이 있으면 지적된 누락·잘못된 연결을 보완하되 승인 기준은 유지한다.
text_samples가 스키마에 있으면 각 길이에 대해 request_index와 요청 body 안의 json_pointer를 지정한다.
본문의 해당 위치는 빈 문자열로 두어도 된다. 시스템이 정확한 길이의 문자열 표본으로 교체한다.
json_pointer는 /필드명 또는 /중첩필드/배열인덱스/필드명 형식이다. 필드의 ~와 /는 ~0과 ~1로 쓴다.
배치는 승인된 입력 필드와 요청을 선택하며, 별도의 관련 없는 필드로 길이 조건을 대신하지 않는다.
"""


def place_text_samples(payload, lengths):
    """Compile explicit model-selected placements, never infer a field from a bad literal."""
    result = copy.deepcopy(payload)
    samples = result.pop('text_samples', None)
    # Already symbolic plans remain valid; final validation still requires every approved length.
    if samples is None:
        return result
    if (not isinstance(samples, list) or len(samples) != len(lengths)
            or [sample.get('length') for sample in samples if isinstance(sample,dict)] != lengths):
        raise ValueError('Text sample lengths must match the approved scenario')
    locations = set()
    for sample in samples:
        if (set(sample) != {'length','request_index','json_pointer'} or type(sample['length']) is not int
                or type(sample['request_index']) is not int or not isinstance(sample['json_pointer'],str)):
            raise ValueError('Invalid text sample placement')
        index = sample['request_index']; pointer = sample['json_pointer']
        if (not 1 <= index <= len(result['steps']) or not pointer.startswith('/') or len(pointer)>2000
                or (index,pointer) in locations):
            raise ValueError('Invalid text sample location')
        locations.add((index,pointer))
        tokens = pointer[1:].split('/')
        target = result['steps'][index-1]['body']
        try:
            for position, token in enumerate(tokens):
                if re.search(r'~(?![01])',token):
                    raise ValueError('Invalid JSON pointer escape')
                token = token.replace('~1','/').replace('~0','~')
                key = int(token) if isinstance(target,list) and re.fullmatch(r'0|[1-9]\d*',token) else token
                value = target[key]
                if position == len(tokens)-1:
                    if not isinstance(value,str) and not (isinstance(value,dict) and set(value)=={'$sample_text'}):
                        raise ValueError('Text sample must replace an explicit string location')
                    target[key] = {'$sample_text':sample['length']}
                else:
                    target = value
        except (KeyError, IndexError, TypeError):
            raise ValueError('Text sample location does not exist') from None
    return result

REVIEW_PROMPT = """당신은 HTTP 검사 계획의 내용 검토자다. 구현 소스·생성 테스트는 제공되지 않는다.
승인 document와 단일 scenario, 제안 case만 비교한다. 각 승인 절차의 모든 조건과 expected가
참조된 HTTP 입력·헤더·상태·본문 검증으로 실제 확인되는지 검토한다.
case의 {"$sample_text":양의정수}는 실행기가 해당 길이 문자열로 변환하는 표본 표현이며
실제 요청에 객체로 전송되지 않는다. 표본이 배치된 필드와 길이를 승인 절차와 비교한다.
승인 expected에 명시한 응답은 기준이다. 문서에 없는 오류 메시지·응답을 추측해 추가하지 않는다.
coverage에 번호가 있다는 이유로 승인하지 않는다. 필드·값·경계·거부 조건·요청 순서와
사후 상태 확인의 의미를 직접 대조한다. 빠진 조건·추정한 기대값·잘못된 연결은 issues로 적는다.
외부 서비스·UI 등 현재 HTTP 형식으로 확인할 수 없는 조건도 문제로 기록한다.
문제가 없을 때만 issues를 빈 배열로 반환한다. 형식: {"issues":["구체적 문제"]}.
"""


def review_case(document, identifier, scenario, case):
    schema = {'type':'object','properties':{'issues':{'type':'array','maxItems':30,
        'items':{'type':'string','minLength':1,'maxLength':2000}}},'required':['issues'],'additionalProperties':False}
    answer = code_model.verify_json(REVIEW_PROMPT, {'document':document,'scenario_id':identifier,
                                                    'scenario':scenario,'case':case}, schema=schema)
    if (set(answer) != {'issues'} or not isinstance(answer['issues'],list) or len(answer['issues'])>30
            or any(not isinstance(i,str) or not i.strip() or len(i)>2000 for i in answer['issues'])):
        raise ValueError('Invalid verification content review')
    return answer
