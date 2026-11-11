"""Independent verifier context contains the approval, never implementation chat or tests."""

from dev_agent import code_model, model, verification_plan

PROMPT = """당신은 독립 검증 에이전트다. 코드 작성자와 대화·지시를 공유하지 않는다.
입력은 고객이 승인한 문서뿐이다. 구현 소스나 생성 테스트를 기준으로 기대 결과를 정하지 않는다.
모든 정상·예외·권한 시나리오를 직접 HTTP 요청으로 검사할 계획을 JSON 하나로 작성한다.
시나리오 ID는 요구사항ID:문서 내 시나리오 순번(1부터)이다. 각 시나리오를 정확히 한 번 포함한다.
각 case 실행 전 앱은 빈 상태로 새로 기동된다. case 안에서는 요청 순서대로 같은 앱을 사용한다.
주소는 127.0.0.1:8080으로 고정된다. path는 /로 시작하는 경로다. 리다이렉트는 따르지 않는다.
승인된 상태 코드, Content-Type과 전체 응답 본문을 정확히 검사한다. body는 요청할 JSON 또는 null이다.
권한 case는 직접 API 요청과 401/403/404 거부 검사를 반드시 포함한다.
각 steps 항목은 사전 준비 요청을 포함해 expected를 갖는다. format은 json 또는 text다.
문서에 없는 경로·자격증명·기대 결과를 추측하거나 기준을 낮추지 않는다.
UI·외부 서비스·동적 ID 등 이 고정 HTTP 형식으로 검사할 수 없거나 명세가 불충분하면
{"error":"지원하지 못하는 시나리오와 필요한 도움"}만 출력한다. 통과 여부는 선언하지 않는다.
형식: {"schema_version":1,"cases":[{"id":"REQ-001:1","steps":[
{"method":"GET","path":"/items","headers":{"X-API-Key":"승인된 키"},"body":null,
"expected":{"status":200,"content_type":"application/json","format":"json","body":{"items":[]}}}]}]}
시나리오별 steps 최대 20개, case 최대 200개, 전체 요청 최대 300개다.
"""


def generate(document):
    payload = code_model.request_json(PROMPT, document)
    if set(payload) == {"error"} and isinstance(payload["error"], str):
        raise model.ModelError("unsupported_verification: " + payload["error"][:2000])
    try:
        return verification_plan.validate(payload, document)
    except ValueError:
        raise model.ModelError("invalid_verification_plan") from None
