"""Plan and review browser checks from approval, without implementation source or tests."""
import copy
import json
import re
import time

from dev_agent.engines.development.generation import official_docs
from dev_agent.engines.qa.verification import browser_interface, browser_obligations, browser_plan
from dev_agent.engines.development.generation import code_model
from dev_agent.platform.models import model
from dev_agent.engines.qa.verification import verification_plan

PROMPT='''당신은 독립 UI 검증 에이전트다. 입력 document는 승인 문서이며 구현 소스·생성 테스트는 없다.
이번 scenario_id/scenario 하나를 실제 브라우저로 확인할 case JSON을 작성한다.
앱은 시나리오마다 새로 기동하고 인증 정보 없는 새 Chromium 문맥에서 /를 연다.
승인된 UI 언어·표시명·업무 규칙·기대값을 바꾸거나 추측하지 않는다.
승인본이 입력·선택 컨트롤의 접근성 이름이나 입력 라벨 자체를 요구하면 해당 시점의 절차에
property="accessible_name"인 expect를 작성한다. 이름으로 찾는 visible/value 검사는 이 관측을 대신할 수 없다.
형식 예시 {"op":"expect","target":{"by":"role","value":"searchbox"},"property":"accessible_name","value":"Search catalog"}.
실제 계획의 역할과 범위는 승인 절차와 브라우저의 인터페이스 표지에서 고른다. 기대 이름은 승인본에서 가져온다.
target은 by=role/label/text, value=역할 또는 라벨/텍스트다. role에는 선택적으로 name을 붙인다.
텍스트·숫자·검색 입력이 해당 시점 화면에 하나이고 승인본에 세부 역할이 지정되지 않았으면
{"by":"input","value":"editable"}을 이름 관측·값 읽기·입력에 일관되게 사용할 수 있다.
나중에 표시되는 입력의 기술 역할을 추정할 필요가 없고, 이름이 달라져도 같은 입력을 찾는다.
checkbox/radio/switch 역할은 checked 불리언 필터를 지원한다. 그룹의 선택 상태는 이 필터와 count로
실제 조건에 맞는 전체 대상을 관측할 수 있다. 특정 선택지 수를 추측하거나 검사 조건을 생략하지 않는다.
role/text/name은 exact 이름으로 찾는다. 같은 대상을 여럿 찾는 조작은 실패하므로 의미가 명확한 대상을 고른다.
일반 버튼은 role=button으로 찾고 버튼 글자 상태는 text/visible로 확인한다.
버튼 target의 bind를 명시한다. 초기 화면에 있는 버튼은 bind="initial"과 초기 name을 사용한다.
나중에 생기거나 교체되는 버튼은 bind=null이며 해당 시점의 현재 name으로 찾는다.
이 옵션은 문서를 열거나 새로고침할 때 exact role/name으로 찾은 단일 DOM 버튼을 보관한다. 모든 시점에 초기 name을
그대로 사용하며 이후 표시 글자는 expect text로 검사한다. 나중에 생기거나 교체되는 요소에는 쓰지 않는다.
동작이 전환된다는 이유만으로 승인된 버튼을 switch/checkbox 역할로 추측하지 않는다.
승인본이 버튼으로 설명한 조작은 위 연결 규칙의 button 대상을 사용한다.
checked는 checkbox/radio/switch 등 체크 가능한 역할의 상태이며 일반 button에는 사용하지 않는다.
value는 입력·선택 컨트롤 값이고 제목·안내·출력 숫자의 표시 내용은 text로 확인한다.
accessible_name 대상은 name 없이 컨트롤 역할로 찾고, 필요하면 within으로 단일 영역을 지정한다.
같은 화면의 같은 컨트롤에 대한 조작과 값·표시 관측에는 그 역할과 within을 그대로 사용한다.
검사하는 컨트롤 이름을 필터로 사용하거나 라벨 조회로 바꾸지 않는다. 다른 컨트롤은 역할이나 별도 영역으로 구분한다.
within은 관측과 현재 대상 조작에서 사용할 수 있다. 초기 버튼 연결과 함께 사용하지 않는다.
문단·generic 등 이름을 가질 수 없는 구조 역할에는 name을 붙이지 않는다. DOM 태그·역할을 추측하지 않는다.
기본 op는 click/check/uncheck(target), fill/select/press(target,value), expect(target,property,value),
http(request), reload다. {"op":"reload"}는 현재 페이지를 같은 브라우저에서 실제로 새로고침한다.
승인된 유지·초기화 동작은 조작 후 reload를 실행하고 화면 값으로 판별한다. 임의 JS·CSS 선택자·셸·외부 URL은 실행할 수 없다.
expect property는 text/value/visible/enabled/checked/count/accessible_name이다. text/value/accessible_name의 값은 문자열,
by=text로 text를 검사할 때는 target.value에 기대 문자열을 한 번만 쓰고 step의 value는 생략한다.
시스템이 같은 문자열을 명시적 text 기대값으로 펼친다. 이름이 바뀐 대상을 과거 text로
찾지 않는다. 상태가 바뀌는 요소의 정체성은 role/label 또는 초기 버튼 연결로 보존한다.
문구가 화면에 나타나는지만 승인된 경우에는 visible을 사용한다. 업무 행에 조작 버튼이 함께 있어도
행 전체의 text가 항목명과 같아야 한다는 조건을 추가하지 않는다.
visible/enabled/checked는 불리언, count는 정수다. text는 표시 텍스트 전체를 공백 정규화해 비교한다.
비표시는 visible=false, 특정 표시 문구의 DOM 부재는 by=text와 count=0으로 확인한다.
expect에 within={"by":"role","value":"list"}처럼 단일 영역을 지정할 수 있다. 이름이 있는 영역은 name을 포함한다.
빈 컬렉션은 지정 영역의 업무 항목 count=0으로 관측한다. 목록 자체의 count=0은 목록 부재를 검사한다.
업무 행마다 승인된 버튼이 있으면 has={"by":"role","value":"button","name":"승인 버튼 이름"}로
해당 버튼을 자손으로 가진 업무 행만 센다. 표의 제목 행을 제외하려면 데이터 셀 역할을 has에 지정한다.
같은 대상과 범위가 전환 전에 표시됐다고 승인본에 있으면 앞서 visible=true로 확인한다.
fill의 value는 문자열 또는 {"$sample_text":승인된 글자수}다. 길이 표본을 직접 세지 않는다.
click만 하고 기능을 확인했다고 하지 않는다. 초기 상태·각 조작 뒤 결과·오류 뒤 상태 보존·초기화를
승인된 steps와 expected에서 빠짐없이 expect로 확인한다. 정상 상태가 기대값의 근거는 아니다.
한 절차 안에 여러 입력·결과 조건이 있으면 모두 별도로 실행·관측한다.
procedures는 승인 steps마다 source_step(1부터), steps, observation, rationale 블록을 작성한다.
approved_procedures의 approved_text가 각 블록이 수행할 원문이다. 첫 절차에 화면 열기와 조작이 함께
있으면 초기 화면 관측 후 그 조작까지 같은 블록에서 수행한다. 초기 관측만으로 첫 절차를 대체하지 않는다.
복합 절차의 모든 조작·반복을 그 블록에서 끝내며 뒤 절차로 밀거나 마지막 절차를 누락하지 않는다.
approved_screen_actions가 지정된 블록은 각 조작을 지정 순서대로 한 번씩 수행한다.
fill의 field는 승인된 입력의 이름이며 target을 선택하는 근거다. 작업을 대체하는 reload나 http를 추가하지 않는다.
nonblank=true인 fill은 승인된 입력에 공백 외 값을 입력한다. 교체 절차에는 기존 값과 다른 짧은 표본을 사용한다.
current=true인 버튼은 초기 연결 없이 현재 이름으로 찾는다.
editable=true인 입력은 이름 검사, 입력 조작, 값·표시 관측에 동일한 이름 없는 editable 대상을 사용한다.
저장으로 기존 값을 교체할 때 이전 값의 부재는 저장 뒤에 확인한다. 저장 전에는 기존 값이 남아 있을 수 있다.
첫 클릭에 before가 있으면 before_click에서 승인된 시작 상태를 화면으로 먼저 관측한다.
between_actions가 있으면 연속 조작 사이의 관측을 그 순서로 담는다. 각 배열은 해당 조작 직후의 expect만 담고,
중간 관측이 필요 없는 간격에는 빈 배열을 사용한다.
steps에는 마지막 관측 이전의 조작과 중간 기대 검사를 실제 실행 순서대로 작성한다. observation에는
이 절차의 마지막 expect 또는 http 한 개를 작성한다. 스키마에 after_observation이 있으면 같은 조작
뒤의 추가 기대 관측을 그 배열에 모두 작성한다. 관측만 필요한 절차는 steps를 빈 배열로 둘 수 있다.
각 조작 뒤 필요한 expect를 같은 순서에 배치한다. 최종 기대 결과가 뒤 절차에 있으면 이 절차에 해당하는
승인 근거로 중간 결과를 확인한다. 중간 상태가 승인 근거에서 도출되지 않으면 임의 값을 만들지 않는다.
승인된 업무 설명에 조작 직후 입력값 자동 채움이 있고 절차에 같은 입력의 변경이 있으면, 값을 덮어쓰기 전에
그 입력의 value를 확인한다. 새로고침 이후 상태는 반드시 reload 뒤에 별도로 관측한다.
절차 사이의 상태는 유지된다. 실행기는 블록을 순서대로 펼치고 실제 실행 순번은 시스템이 계산한다.
번호만 되풀이하지 말고 각 절차의 모든 조건을 실제 입력·조작·관측으로 작성한다.
권한 시나리오에만 access를 public 또는 restricted로 넣는다. public은 승인상 로그인/키 없는
사용이 허용된 경우이며 새 비인증 브라우저에서 실제 기능을 조작·관측한다.
restricted는 UI 숨김만으로 대체하지 않고 http의 직접 API 요청에 승인된 401/403/404 기대값을 포함한다.
http request 형식은 method,path,headers,body,expected(status,content_type,format,body)다.
HTTP 주소는 고정 loopback이고 /로 시작하는 path만 사용한다. 계정·키·응답을 임의로 만들지 않는다.
필요한 기술 정보가 부족하거나 현재 형식으로 검사할 수 없으면 {"error":"부족한 정보와 영향"}을 반환한다.
case 전체를 펼친 조작·관측 합계는 최대40개다. steps 외에 observation과 별도 관측 배열도 합계에 들어간다.
배열의 maxItems는 상한이다. 승인된 절차를 실행하고 결과를 관측했으면 배열을 닫는다.
새로고침을 포함한 조작을 되풀이할 때는 승인된 행동이나 별도로 확인할 상태 변화가 있어야 한다.
전체 조작/관측 최대300개다. 판정을 선언하지 말고 JSON만 출력한다.
previous_proposal이 있으면 지적한 오류만 승인 기준에 맞춰 보완한다. condition_index는
approved_expected_conditions의 원문을 가리킨다. 각 지적 조건을 해당 시점에 실제로 확인한다.
negative_observation이 있으면 명확한 승인 문구에서 도출한 관측 조건이다. 같은 표시 문구의 관측을
지정된 속성·값·영역에서 수행한다. source_step이 주어지면 그 절차 조작 뒤, after_reload면 reload 뒤 확인한다.
collection_observation은 지정 절차에서 컨테이너 내부의 업무 항목 count=0을 뜻한다. row_buttons가
있으면 승인된 이름 하나를 정확히 has에 사용한다. 표·그리드의 제목 행을 제외하려면 데이터 셀을 has에 사용한다.
목록·표 자체가 없는지 확인하는 관측은 추가하지 않는다.
observed_label이 있어도 그 이름의 컨테이너를 count=0으로 확인하지 않는다. 빈 컬렉션을 확인하는 관측은 항목 수 검사 한 개다.
빈 값을 제출한 뒤의 결과는 제출 뒤에 관측한다. 제출 전 between_actions에서 오류 표시를 요구하지 않는다.
replacement_observations는 지정 절차의 새 값 표시와 이전 값 부재 검사다. 두 관측 모두 해당 조작 뒤에 작성한다.
after_click이 지정되면 버튼을 누른 뒤 관측한다. visible_observation은 지정 절차 후반에 문구를
지정된 영역에서 visible=true로 확인한다. after_reload가 true이면 reload 뒤에 관측한다.
approved_prefills가 있으면 지정 절차에서 해당 버튼을 누르고 같은 입력을 수정하기 전에 승인된 value를 관측한다.
approved_control_names가 있고 스키마에 name_observations가 있으면 해당 source_step에 승인 순서대로 작성한다.
after_step은 그 절차의 steps에서 컨트롤이 나타난 직후의 삽입 위치다. 0이면 steps 앞이다.
컨트롤을 조작하기 전에 관측한다. target은 이름 없는 컨트롤 역할 또는 editable 입력이다.
within은 승인에서 해당 입력이 속하는 영역이 분명하고 기술 표지로 식별할 수 있을 때만 사용한다.
시스템이 승인된 이름을 비교한다. steps에는 같은 이름 관측을 중복 작성하지 않는다.
name_observations 필드가 없는 스키마에서는 steps에 accessible_name 관측을 작성한다.
앞선 절차에서 같은 컨트롤의 값이나 표시 여부를 확인할 때도 승인 이름으로 조회하지 않는다.
초기 표지에 해당 입력이 없고 나중에 단일 텍스트 계열 입력에 값을 쓰거나 비우는 절차라면
name_observations의 target과 모든 관련 fill/value/visible 조작에 {"by":"input","value":"editable"}을 사용한다.
삭제·초기화 뒤 컬렉션이 비어 있어야 하면 새로고침 등 승인된 조작 이후에 해당 상태를 관측한다.
빈 입력을 거부하는 안내는 저장된 항목이 없다는 증거가 아니다.
각 항목에 승인된 전용 버튼이 있으면 빈 제출 예외는 빈 문자열을 입력하고 제출한 뒤
현재 항목 버튼의 count=0으로 관측한다. 승인된 영역의 구조를 검사하는 경우에만 영역 자체의 수를 센다.
empty_records_observation은 승인본이 각 항목의 버튼을 명시한 경우다. 실제 항목의 버튼을
사용한 뒤 새로고침을 수행하고, 같은 현재 버튼과 삭제 직전에 보인 항목 문구의 개수를 모두 0으로 확인한다.
after_observation으로 항목 문구를 검사할 때 by=text, property=count, value=0을 작성한다.
빈 제출이 확정값과 편집 상태를 유지해야 하면 제출 직후 확정값의 화면 표시와 편집 컨트롤을
각각 관측한다. 입력 필드에 남은 값만으로 확정값을 판단하지 않는다.
retained_display_observation이 있으면 시스템이 초기 표시와 제출 뒤 같은 DOM 텍스트를 관측한다.
지정 절차에서 승인 버튼을 누르고, 오류 문구와 편집 상태 유지도 별도로 확인한다.
제출 뒤에만 오류를 확인하고 보존값이 편집 중에 계속 보인다는 조건을 추가하지 않는다.
승인 설명이 편집 진입 시 현재 확정값을 채우도록 한다면 새 값 저장을 확인한 뒤
승인된 진입 조작을 다시 실행하고 같은 입력에 새 값이 채워지는지 관측한다. 저장 결과와 진입 버튼의 재표시는
저장 직후, 다시 진입하기 전에 확인한다. 최초 표시와 편집 중 표시를 혼용하지 않는다.
approved_readback이 있으면 저장 조작 직후 승인된 화면 표시를 먼저 관측한다. 시스템이 그 뒤 재진입과 값 읽기를 붙인다.
approved_editor_transitions가 있으면 지정 절차에서 open 버튼, 변경값 입력, submit 버튼 순서로 조작한다.
시스템이 편집 진입 직후 현재 submit 버튼 존재를 관측한다.
approved_initial_display는 시스템이 첫 조작 전에 관측한다. 최초 상태만 규정한 문구는 화면 전환 뒤 반복해서 요구하지 않는다.
steps가 지정 버튼 클릭으로 시작해야 하는 절차는 그 클릭을 맨 앞에 쓴다. 승인된 클릭 직전 관측이 필요한 경우
스키마의 before_click에 작성한다. 그 절차의 결과는 클릭 이후에 확인한다.
저장으로 기존 항목을 교체하고 별도 새로고침 절차가 승인되면, 생성 직후 원본 텍스트를 visible=true로 확인한다.
시스템은 그 값과 편집 입력값을 사용해 새로고침 뒤 원본 부재와 새 항목 표시를 관측한다.
'''

REVIEW='''당신은 독립 UI 검사 계획의 내용 검토자다. 승인 document와 단일 scenario/case만 받는다.
구현 소스·생성 테스트·실제 실행 결과는 받지 않는다. 승인 절차와 기대값의 모든 조건이 실제 입력,
조작 뒤 expect/http의 값·순서·관측으로 확인되는지 검토한다. 잘못된 값·누락·임의 추가를 지적한다.
역할/라벨/표시명은 승인본과 맞아야 한다. 명세에 없는 복잡한 화면 구조나 선택자를 추측하지 않는다.
승인본이 입력·선택 컨트롤의 이름 또는 라벨 자체를 확인하라고 명시하면 accessible_name으로 확인해야 한다.
해당 조건에 visible/value만 있고 accessible_name이 없으면 누락으로 판정한다.
accessible_name의 target 역할·영역과 기대 이름의 승인 근거를 대조한다.
접근성 이름을 검사한 컨트롤의 값·표시 관측과 조작이 같은 이름 없는 역할과 영역을 사용하는지 대조한다.
같은 컨트롤을 이름이나 라벨로 다시 찾거나, 다른 컨트롤을 조작해 승인 절차를 대신하면 contradictory로 판정한다.
approved_control_names의 각 관측을 해당 source_step의 checked_steps에서 직접 인용한다.
empty_records_observation은 새로고침 뒤 버튼 개수와 항목 문구 개수 관측을 모두 인용한다.
replacement_observations의 새 값 표시와 이전 값 부재를 지정 절차에서 각각 인용한다.
retained_display_observation은 제출 직후 같은 DOM 텍스트 개수 관측을 오류 문구와 편집 상태 관측과 함께 인용한다.
번호·coverage rationale만으로 승인하지 않는다. 복합 조건, 오류 후 데이터 유지, 초기화도 대조한다.
permission의 public/restricted가 승인된 역할·권한과 맞는지 확인한다. 제한된 API는 직접 거부 검사가
필요하고 공개 UI는 인증 없이 실제 사용해야 한다. 승인을 낮춰 public으로 분류하면 문제다.
{$sample_text:정수}는 실행기가 정확한 길이 문자열로 만든다. 표본 필드·길이·기대 결과를 대조한다.
승인 절차마다 source_step, status, checked_steps, reason으로 판정한다.
status는 모든 승인 조건을 검사하면 covered, 조건 누락은 missing, 틀린 값/실행 불가/권한 위반은
contradictory다. checked_steps는 해당 절차의 실제 steps 순번(1부터)이며 기대 검사를 참조한다.
reason에 실제 대상·값·순서와 승인 조건의 일치/누락/모순을 설명한다. 번호 반복만으로 covered라 하지 않는다.
긍정적인 설명은 covered로 분류한다. 수정이 필요한 실제 문제만 missing/contradictory로 분류한다.
case.procedures는 승인 절차 source_step별 블록이며 각 steps는 실제 실행 순서의 조작과 기대 검사다.
approved_procedures의 각 approved_text와 같은 번호 블록을 직접 대조한다. 초기 상태 관측만 있는
블록이 승인된 조작·반복·초기화를 대신할 수 없다. 다른 블록에 조작이 있어도 이 절차 누락은 missing이다.
조작의 시작 상태가 승인 절차에 명시되면 조작 전 실제 화면 관측을 인용한다. 조작 뒤 관측으로 대체할 수 없다.
bind="initial" 버튼은 초기 exact role/name으로 연결한 동일 DOM 요소다. name은 이후 표시 상태가
아니므로 변경된 버튼 text 기대값과 초기 name이 다르다는 이유로 모순이라 하지 않는다.
앞 expect 후에 다음 조작과 expect로 이어진다. 각 expect의 target/property/value가 해당 시점의
승인 조건을 검사하는지 대조한다. 블록 사이의 상태 변화와 시점을 구분하며 다른 블록의 값을 섞지 않는다.
업무 설명이 승인한 입력값 자동 채움은 사용자 입력으로 덮어쓰기 전의 value 관측으로 대조한다.
새로고침 직전 관측은 새로고침 뒤 상태의 근거가 아니다. 빈 컬렉션은 업무 항목 수를 인용한다.
true/false만 보고 앱 상태를 단정하지 말고 실제 target·property·value를 함께 해석한다.
문제를 인용할 때는 source_step과 그 블록의 조작/관측을 구체적으로 대조한다.
가독성·취향·스타일을 추가 승인 기준으로 만들지 않는다. 한도 내 단순 중복 관측은 그 자체로 문제가 아니다.
서로 다른 요소를 role/label/text로 각각 찾는 것은 합법적이다. 선택자 방식의 일관성을 요구하지 않는다.
같은 대상의 다른 시점 상태를 별도 관측하고 조작 뒤 기대 상태를 확인하는 것은 정상 실행 순서다.
실제로 빠진 승인 조건이 없는데 개선 조언을 만들려고 부정 판정하지 않는다.
이 단계에서는 아직 앱을 실행해 이 case를 관측하지 않았다. expect.value는 실제 관측값이 아니라
실행 후 대조할 기대값이다. '실제로 다른 값이 나왔다'는 실행 결과를 만들어내지 않는다.
제안에 쓰인 입력·조작·기대값을 승인 규칙에 따라 순서대로 해석한다. 가상 앱 결함 때문에
기대값과 다른 결과가 나올 수 있다는 추측은 올바른 검사 계획을 거부할 이유가 아니다.
초기 인터페이스 표지는 조작 이후의 상태를 증명하지 않는다. 입력창의 버튼용 visible_text가 비어
있는 것은 입력값/출력값을 관측했다는 뜻이 아니다. 해당 필드는 버튼 표시명 전용이다.
approved_expected_conditions는 시스템이 scenario.expected 원문 전체를 문장 구획으로 나눈 목록이다.
expected_conditions는 목록의 각 condition_index마다 status, reason과
observations(source_step, step_index)을 작성한다. 해당 조건을 직접 확인하는 참조가 없으면 missing으로 판정한다.
한 구획 안의 복합 조건도 전부 대조한다. observations는 실제
expect/http 순번이다. 각 조건의 대상·값·시점이 확인돼야 covered다. '계속/항상/각 조작 뒤' 같은
지속 조건은 초기 관측 한 번으로 확인할 수 없다. 필요한 각 시점의 검사가 빠지면 missing이다.
조건마다 scope도 판정한다. 시나리오 전체에 걸쳐 같은 상태를 유지해야 하는 불변 조건은 throughout,
특정 시점·조작 후 또는 서로 다른 상태의 조건은 specific이다. 조건부 유지와 값의 변화는 specific이다.
여러 절차의 서로 다른 결과를 한 구획에서 검토할 때 각 조작 직후에만 확인하는 결과의 scope는
specific이다. 새로고침 후 상태를 확인하는 조건도 그 시점의 관측이다. throughout를 선택할 때
같은 상태가 처음부터 모든 조작 뒤에도 유지되어야 한다는 근거를 승인 원문에서 설명한다.
approved_expected_conditions의 scope가 specific이면 원문이 각 관측 시점을 명시한 것이다.
screen_checkpoints의 각 항목은 초기 화면 또는 지정 버튼 클릭 직후부터 다음 조작 전까지의 관측이다.
상태 조건은 정확한 표시 text 또는 그 문구의 visible을, control 조건은 지정 버튼의 enabled 값을 인용한다.
시점마다 하나씩 해당 expect를 인용한다. 화면 상태 변화와 버튼 활성 변화 모두 specific이다.
항목이 남지 않아야 하는 조건은 컬렉션 또는 승인상 저장 항목을 식별하는 실제 표지의 관측을 인용한다.
다른 조작의 오류 메시지나 빈 입력 안내로 대신하면 missing이다.
throughout의 observations는 지속돼야 할 expect 템플릿을 인용한다. 같은 target/property/value의
검사가 초기와 모든 조작 뒤에 있어야 한다. 표시명으로 바뀌는 요소는 동일 초기 연결을 사용한다.
명세에 지속 조건이 있는데 specific으로 바꿔 검사를 생략하지 않는다.
case의 각 steps에는 시스템이 계산한 블록 내부 step_index가 표시돼 있다. 참조는 이 번호를
사용하며 전체 case의 누적 순번과 혼동하거나 직접 항목 수를 다시 세지 않는다.
'''

INTERFACE='''
ui_interface가 있으면 같은 생성본의 격리 화면에서 수집한 기술 인터페이스 표지다.
역할·라벨·버튼 표시명·이름 있는 영역·초기 화면의 영역 역할 개수를 선택자 연결에 사용할 수 있다.
구현 소스·입력값·출력 본문은 없으며 기대값·업무 규칙의 근거는 오직 승인 document다.
예를 들어 라벨의 장식 문자를 실제 표지에 맞출 수 있지만 승인된 결과를 관측값으로 바꾸면 안 된다.
필수 요소가 수집되지 않았다고 승인 조건을 생략하거나 부재를 정상으로 인정하지 않는다.
현재 버튼 표시명은 초기 연결 정보이며 조작 이후 이름과 상태는 승인 규칙에 따라 검사한다.
observed_scope가 지정된 조건은 이전 상태와 조작·새로고침 뒤에 동일한 within을 사용한다.
observed_scope의 역할을 name으로 반복하거나 다른 이름을 추가하지 않는다.
업무 문서의 목록은 실제 UI에서 표나 그리드일 수 있다. 승인에서 기술 역할을 지정하지 않았다면
수집된 역할과 이름으로 연결하고, 동일한 업무 컬렉션을 확인하는 다른 관측에서도 같은 영역을 사용한다.
'''


STORAGE='''
이 생성본은 localStorage를 사용한다. 승인된 손상 예외에서는 화면에서 데이터를 저장한 다음
{"op":"corrupt_storage"}, {"op":"reload"} 순서로 실행한다. 기존 JSON 값만 손상시키며 키나 값을 지정하지 않는다.
승인된 저장 실패 예외에서는 {"op":"block_storage_writes"} 후 저장을 시도한다. 그 시나리오의 setItem 쓰기가 거부된다.
두 동작은 준비 단계다. 승인된 예외 표시와 기존 데이터 상태는 실제 화면으로 확인한다.
승인 절차가 저장 준비로 시작하면 지정된 준비 동작부터 실행한다. 준비 동작을 앱의 HTTP 요청으로 대체하지 않는다.
새로고침 뒤 유지·복구가 승인됐으면 reload와 그 뒤의 관측이 모두 있어야 한다.
쓰기 실패 후 마지막 저장 상태 유지가 승인된 경우 오류를 관측한 직후 그 상태를 확인한다.
같은 승인 요구사항에 필터·검색·정렬처럼 저장 상태를 다시 보여주는 조작이 있으면 같은 페이지에서
그 조작을 통해서도 마지막 저장 상태가 유지되는지 확인한다. 실패한 입력을 찾을 수 있는 조건으로
조회하고, 조회 조건을 해제하거나 기존 항목을 찾는 조건으로 바꿔 저장된 항목이 유지되는지 확인한다.
새로고침 전에 이 관측을 완료한다. 새로고침은 현재 페이지의 상태를 초기화하므로 대신할 수 없다.
조회 조작의 입력·대상·기대 결과는 승인된 동작과 현재 사례의 데이터에서 도출한다. 해당 조회 동작이
승인되지 않은 경우 추가하지 않는다. 이 관측을 관련 상태 유지 조건의 근거로 연결한다.
'''


PUBLIC_DATA = """
public_data_transport가 있는 요구사항의 승인 조회 조작에는 public_data_fixture로 응답을 등록하고
버튼을 조작한 뒤 같은 fixture 번호를 public_data_observe로 확인한다. query의 키와 값은 실제 조회를
기대하는 파라미터이며 값은 문자열이다. 지표 조회에는 해당 요구사항의 indicator_codes_by_requirement
코드를 사용한다. body는 응답 본문의 문자열이다. 정상 응답의 관측값은
검증용 입력으로 직접 정한다. 오류에는 승인된 상황에 맞는 상태나 잘못된 JSON 본문을 사용한다.
승인된 연속 조회는 첫 응답에 hold=true를 사용하고 실제 요청을 관측한다. 두 번째 조회와 화면 결과를
관측한 다음 public_data_release로 첫 응답을 보내고 최신 화면 결과가 유지되는지 관측한다.
이 동작은 현재 앱의 고정 공개 API 규격만 모형으로 실행한다. 외부 주소를 호출하지 않는다.
required_public_data가 출력 형식에 있으면 실제 조회를 조작하는 source_step과 쿼리·응답을 지정한다.
null은 승인 시나리오가 외부 응답 없이 로컬 동작만 검사할 때만 사용한다.
빈 응답, 일시적인 공급자 실패, 응답 지연을 재현하는 시나리오에는 각각 응답을 준비한다.
빈 데이터는 계약의 정상 빈 본문을 사용한다. HTTP 실패에는 계약의 오류 상태와 본문을 사용한다.
error_status 필드가 있으면 승인 조건을 재현하는 HTTP 오류 상태를 선택한다. 시스템이 계약의 오류 본문을 만든다.
screen_text에는 이 응답 이후 화면에 보여야 할 실제 값과 승인된 표시 문구를 각각 적는다.
성공 결과를 표시해야 하면 고정 규격에 맞춰 비어 있지 않은 응답을 만들고, 본문에 넣은 값을 화면에서도 확인한다.
sample_value 필드가 있으면 승인 조건에 맞는 시험 숫자를 넣는다. 시스템이 해당 쿼리의 정상 JSON 응답과
그 값의 표시 검사를 만든다. 승인된 숫자 형식이 없으면
자리 구분이 필요 없는 간단한 정수를 선택한다. 승인 절차가 빈 결과를 요구하는 경우에만 sample_value를
null로 두고 screen_text에 승인된 빈 결과 표시를 적는다.
source_text 필드가 있으면 승인된 출처 표시에서 보여야 할 실제 제공자 명칭을 여기에 적는다.
승인 기대 결과가 출처 표시를 요구하면 반드시 명칭을 작성한다. 출처 표시 요구가 없을 때만 null을 사용한다.
문서에 지정된 제공자 명칭만 사용한다. 별칭·번역·괄호를 덧붙이지 않는다.
screen_text에는 실제 화면에 나타나는 알림 문구만 적는다. 표시 여부를 설명하는 문장 전체를 적지 않는다.
성공 응답에 별도로 승인된 화면 조건이 있으면 steps에서 관측한다. 이미 생성되는 숫자나 출처를
되풀이하거나 승인에 없는 머리말, 구두점, 숫자 형식 등을 추가하지 않는다.
기대 문장 전체나 영역 이름·개수로 값 검사를 대신하지 않는다.
검사기가 등록, 요청 관측, 각 화면 문구의 표시 관측을 순서대로 배치한다. 응답을 지정한 조회 절차의
observation 스키마가 null을 허용하면 null로 두고, 승인된 중간 관측은 steps에 배치한다.
required_public_data가 null인 로컬 절차에는 실제 화면 observation을 작성한다. fixture 번호 20은 예약이다.
"""

OVERLAP = """
earlier/latest 형식이면 같은 source_step에 앞선 조회와 최신 조회를 순서대로 조작한다.
해당 절차의 steps는 빈 배열, observation은 null이다. 각 응답의 inputs에 입력 조작을, submit에 제출 조작 하나를 작성한다.
earlier에는 앞선 응답의 sample_value 또는 error_status, latest에는 최신 응답의 sample_value와 source_text를 지정한다.
표시 형식이 지정되지 않은 경우 두 응답에 쉽게 구별할 수 있는 작은 정수를 사용한다.
시스템이 첫 응답을 보류하고 최신 결과를 검사한 뒤 보류를 해제하여 같은 결과를 다시 검사한다.
"""

PUBLIC_DATA_REVIEW = """
public_data_fixture.body는 독립 검사가 제공하는 응답이다. public_data_observe는 요청만 입증한다.
그 다음의 expect 중 by=text_fragment, visible=true는 대상 문자열이 실제 화면에 포함되는지 확인한다.
승인된 결과의 값은 모형 응답과 대조하고, 출처 등 함께 표시해야 할 내용은 승인 문서와 대조한다.
출처 표시 조건에는 실제 제공자 이름의 관측을 별도로 인용한다. 값·조회 조건의 관측만 있으면 missing이다.
빈 응답은 정상 값 표시를 검사할 수 없다. 승인된 값을 모두 직접 확인하는 관측을 인용한다.
표시 문구가 단순히 시나리오 설명이나 영역명일 경우 실제 결과를 확인하지 못한 것이다.
값이나 출처에 승인되지 않은 머리말·구두점·형식을 붙인 기대 문구는 과도한 검사로 지적한다.
fixture는 시험 준비 단계다. 승인된 입력과 클릭, 요청 관측, 실제 결과 검사를 순서대로 평가한다.
외부 응답 예외를 재현할 때는 브라우저 요청에 모형 응답을 준비한다. 앱과 별개인 직접 HTTP 요청은 그 예외를 만들지 못한다.
public_data_outcome은 승인 문서에서 결정한다. 계획이 어떤 fixture를 골랐는지에 맞춰 분류하지 않는다.
local은 조회 없이 끝나는 동작, observation은 값을 돌려주는 정상 조회, empty는 성공했으나 관측값이 없는 조회,
http_error는 오류 상태를 돌려주는 조회, scripted는 순서 역전 등 직접 응답 단계를 구성해야 하는 조회다.
observation/empty/http_error가 선택지에 없는 계약은 scripted를 사용한다. 오류 상태 응답은 빈 정상 응답이 아니다.
"""


OVERLAP_REVIEW = """
earlier_success와 earlier_error는 보류된 첫 요청이 승인 절차에서 성공해야 하는지 실패해야 하는지에 따라 고른다.
두 번째 요청의 성공은 이 분류에 영향을 주지 않는다. 보류 해제 전후의 최신 값과 출처 검사를 검토한다.
"""


def screen_action_schema(action, definitions, initial_names):
    if action['op'] == 'click':
        target = browser_obligations.role_schema(('button',), [action['name']])
        target['properties']['bind'] = ({'enum':[None,'initial']} if not action.get('current') and action['name'] in (initial_names or ())
                                        else {'type':'null'})
        target['required'].append('bind')
        properties = {'op':{'type':'string','const':'click'}, 'target':target,
                      'within':definitions['Click']['anyOf'][0]['properties']['within']}
        return {'type':'object','properties':properties,'required':['op','target'],'additionalProperties':False}
    if action['op'] == 'fill':
        schema = definitions['Fill']
        properties = dict(schema['properties'])
        value = ({'type':'string','minLength':1} if action.get('nonblank')
                 else {'type':'string','const':action['value']})
        properties['value'] = value
        if action.get('editable'):
            properties['target'] = {'$ref':'#/$defs/EditableInput'}
        return {**schema, 'properties':properties}
    return {'$ref':'#/$defs/Reload'}


EDIT_CHECKPOINTS = '''
approved_edit_checkpoints의 create, edit, reload, delete는 시스템이 관측을 배치할 절차 번호다.
해당 절차의 steps에는 조작만 쓰고 observation은 null로 제출한다. 이름 관측 필드가 있으면 작성한다.
'''

SUBMISSION_CHECKPOINT = '''
blank_submission_observation 또는 public_creation_observation이 있는 절차의 steps에는 승인된 입력과 제출 조작만 쓰고
observation은 null로 제출한다. 시스템이 제출의 결과를 관측한다. 이름 관측 필드가 있으면 작성한다.
'''

RETAINED_EDIT_CHECKPOINT = '''
retained_edit_observation이 있으면 각 절차의 steps에는 승인된 조작만 쓰고 observation은 null로 제출한다.
시스템이 초기 확정값과 제출 뒤 오류 표시, 확정값 보존, 편집 입력의 표시를 관측한다.
이름 관측 필드가 있는 경우에만 스키마에 맞춰 작성한다.
'''

REQUIRED_OBSERVATIONS = '''
required_observations는 시스템이 확인한 필수 관측 참조다. covered 판정 시 observations의 시작에
같은 순서로 모두 인용하고, 같은 조건의 다른 결과에 필요한 참조도 뒤에 붙인다.
해당 관측으로 결과를 확인할 수 없는 경우에는 결함을 설명한다.
'''


STATIC_SCREEN = '''
이 시나리오는 브라우저 화면에서만 확인한다. URL이나 API 동작을 추정하지 않는다.
조작은 현재 브라우저에서 실행하고 각 절차의 마지막 관측은 화면 expect로 작성한다.
'''

SCREEN_CHECKPOINTS = '''
screen_checkpoints의 초기 항목은 첫 클릭 전에 확인한다. 이후 각 클릭 직후부터 다음 클릭 전에
표시 text 또는 정확한 문구의 visible을 검사한다. 시스템이 상태 관측에 연결된 control의 enabled 검사를 추가한다.
클릭을 추가하거나 시점을 건너뛰지 않는다.
'''

TRUNCATED_RESPONSE = """
이 시나리오의 이전 응답은 response_truncated로 끝났다. 각 근거는 한 문장으로 작성하고 중복 조작·관측을
제거한다. 서로 다른 시점의 필수 관측과 승인된 조건을 모두 유지한다. 스키마에 맞는 JSON 객체 하나만 출력한다.
"""

OVERSIZED_PROPOSAL = """
이전 계획을 펼친 결과가 case 한도를 초과했다. procedure_counts는 자동으로 삽입된 관측까지 포함한 절차별 개수다.
기존 계획을 이어 쓰지 말고 승인 원문에서 필요한 조작과 관측을 다시 구성한다. 각 조작은 승인된 횟수만 수행하고
같은 상태를 같은 방법으로 다시 확인하지 않는다. 다른 시점·대상·조건의 필수 관측은 유지한다.
모든 승인 조건을 한도 안에서 확인할 수 없으면 이유를 error로 반환한다.
"""


def generate(document,audit=None,ui_interface=None,allow_storage=False,public_data=None,interface=None):
    proposal_prompt=PROMPT+STORAGE if allow_storage else PROMPT
    review_prompt=REVIEW+STORAGE if allow_storage else REVIEW
    protocol=verification_plan.digest([proposal_prompt,review_prompt,INTERFACE,EDIT_CHECKPOINTS,
                                       SUBMISSION_CHECKPOINT,RETAINED_EDIT_CHECKPOINT,REQUIRED_OBSERVATIONS,SCREEN_CHECKPOINTS,
                                       TRUNCATED_RESPONSE,OVERSIZED_PROPOSAL]+
                                      ([STATIC_SCREEN] if interface=='browser-static' else [])+
                                      ([PUBLIC_DATA,PUBLIC_DATA_REVIEW,OVERLAP,OVERLAP_REVIEW] if public_data else []))
    def request(stage,prompt,payload,schema):
        begin=time.monotonic()
        if ui_interface is not None:
            payload={**payload,'ui_interface':ui_interface}
            prompt+=INTERFACE
        if public_data and payload['scenario']['requirement_id'] in public_data['requirement_ids']:
            payload={**payload,'public_data_transport':public_data}
            prompt+=PUBLIC_DATA if stage=='proposal' else PUBLIC_DATA_REVIEW
            if reversed_responses:
                prompt+=OVERLAP if stage=='proposal' else OVERLAP_REVIEW
        try:
            answer=code_model.verify_json(prompt,payload,schema=schema)
        except model.ModelError as error:
            if audit and str(error)=='response_truncated':
                audit({'stage':stage+'_error','scenario_id':payload['scenario_id'],'protocol_sha256':protocol,
                       'elapsed_seconds':round(time.monotonic()-begin,3),'payload':{'error':str(error)}})
            raise
        if audit:audit({'stage':stage,'scenario_id':payload['scenario_id'],'protocol_sha256':protocol,
            'elapsed_seconds':round(time.monotonic()-begin,3),'payload':answer})
        return answer
    cases=[]
    schema=browser_plan.Case.model_json_schema()
    definitions=schema.pop('$defs')
    if not public_data:
        items=schema['properties']['steps']['items']
        for name in ('PublicDataFixture','PublicDataAction'):
            items['oneOf'].remove({'$ref':'#/$defs/'+name})
            del definitions[name]
        for action in browser_plan.PUBLIC_DATA_ACTIONS:
            del items['discriminator']['mapping'][action]
    if not allow_storage:
        items=schema['properties']['steps']['items']
        storage_reference='#/$defs/StorageAction'
        items['oneOf'].remove({'$ref':storage_reference})
        for action in browser_plan.STORAGE_ACTIONS:
            del items['discriminator']['mapping'][action]
        del definitions['StorageAction']
    definitions['ButtonTarget']['required'].append('bind')
    initial_names=initial_button_names(ui_interface) if ui_interface is not None else None
    if initial_names is not None:
        button=definitions['ButtonTarget']
        current=copy.deepcopy(button);current['properties']['bind']={'type':'null'}
        variants=[current]
        if initial_names:
            initial=copy.deepcopy(button)
            initial['properties']['bind']={'type':'string','const':'initial'}
            initial['properties']['name']['enum']=initial_names
            variants.append(initial)
        definitions['ButtonTarget']={'anyOf':variants}
    expected=definitions['Expect']
    expected['properties']['target']['anyOf'].remove({'$ref':'#/$defs/TextFragmentTarget'})
    editable_target={'$ref':'#/$defs/EditableInput'}
    expected['properties']['target']['anyOf'].remove(editable_target)
    del definitions['TextFragmentTarget']
    label_target=copy.deepcopy(definitions['TextTarget'])
    label_target['properties']['by']={'type':'string','const':'label'}
    definitions['LabelTarget']=label_target
    named_target=copy.deepcopy(expected['properties']['target'])
    for reference in named_target['anyOf']:
        if reference.get('$ref')=='#/$defs/TextTarget':reference['$ref']='#/$defs/LabelTarget'
    def role_subset(name,roles):
        value=copy.deepcopy(definitions['RoleTarget'])
        value['properties']['value']={'type':'string','enum':sorted(roles)}
        definitions[name]=value
        return {'anyOf':[{'$ref':'#/$defs/'+name},{'$ref':'#/$defs/TextTarget'}]}
    input_target=role_subset('InputTarget',browser_plan.INPUT_ROLES)
    input_target['anyOf'].append(editable_target)
    accessible_target=copy.deepcopy(definitions['RoleTarget'])
    accessible_target['properties']['value']['enum']=sorted(browser_plan.NAMEABLE_CONTROLS)
    accessible_target['properties'].pop('name')
    accessible_target={'anyOf':[accessible_target,editable_target]}
    fill_target=role_subset('FillTarget',browser_plan.INPUT_ROLES-{'listbox'})
    fill_target['anyOf'].append(editable_target)
    select_target=role_subset('SelectTarget',{'combobox','listbox'})
    check_target={'$ref':'#/$defs/CheckableTarget'}
    definitions['Fill']['properties']['target']=fill_target
    definitions['Select']['properties']['target']=select_target
    click=definitions['Click'];regular=copy.deepcopy(click);regular['properties']['op']={'const':'click','type':'string'}
    check=copy.deepcopy(click);check['properties']['op']={'type':'string','enum':['check','uncheck']};check['properties']['target']=check_target
    definitions['Click']={'anyOf':[regular,check]}
    variants=[]
    for properties,value_type,target in ((['text'],'string',None),(['value'],'string',input_target),
            (['accessible_name'],'string',accessible_target),
            (['visible','enabled'],'boolean',None),(['checked'],'boolean',check_target),(['count'],'integer',None)):
        variant=copy.deepcopy(expected)
        variant['properties']['property']={'type':'string','enum':properties}
        variant['properties']['value']={'type':value_type}
        if properties==['text']:variant['properties']['target']=named_target
        if properties==['visible','enabled']:
            variant['properties']['target']['anyOf'].append(editable_target)
        if target:variant['properties']['target']=target
        if value_type=='string':variant['properties']['value']['maxLength']=8192
        if value_type=='integer':variant['properties']['value'].update(minimum=0,maximum=1000)
        variants.append(variant)
    literal=copy.deepcopy(expected)
    literal['properties'].pop('value');literal['required'].remove('value')
    literal['properties']['property']={'type':'string','const':'text'}
    literal['properties']['target']={'type':'object','properties':{
        'by':{'type':'string','const':'text'},'value':{'type':'string','minLength':1,'maxLength':500}},
        'required':['by','value'],'additionalProperties':False}
    variants.append(literal)
    definitions['Expect']={'anyOf':variants}
    error_schema={'type':'object','properties':{'error':{'type':'string','minLength':1}},
           'required':['error'],'additionalProperties':False}
    approved_scenarios=verification_plan.scenarios(document)
    try:
        for identifier,scenario in approved_scenarios.items():
            linked_lookup=bool(public_data and scenario['requirement_id'] in public_data['requirement_ids'])
            sample_observation=(linked_lookup and public_data['path']==official_docs.OBSERVATIONS_PATH)
            reversed_responses = sample_observation and any(
                browser_obligations.reversed_responses(step) for step in scenario['steps'])
            approved_procedures=[{'source_step':i,'approved_text':text} for i,text in enumerate(scenario['steps'],1)]
            focused_document=copy.deepcopy(document)
            requirement=next(item for item in focused_document['content']['requirements'] if item['id']==scenario['requirement_id'])
            description=requirement.get('description','')
            approved_clicks=browser_obligations.approved_button_clicks(description,scenario['steps'],initial_names)
            # Mixed browser/API and fixture-driven flows keep their original contract.
            direct_http = scenario.get('http_checks') or re.search(
                r'\b(?:API|HTTP|401|403|404)\b', ' '.join([*scenario['steps'],scenario['expected']]), re.I)
            screen_only = interface == 'browser-static' and not direct_http and not linked_lookup
            screen_observation = screen_only or (
                sample_observation and scenario['kind']!='permission' and not scenario.get('http_checks'))
            screen_reload = screen_only and re.search(
                r'\b(?:reload|refresh|reopen|revisit)\w*\b|새로\s*고침|다시\s*(?:열|불러|로드|접속)|재(?:접속|로딩)',
                ' '.join([description, *scenario['steps'], scenario['expected']]), re.I)
            step_items = schema['properties']['steps']['items']
            if screen_observation:
                step_items = copy.deepcopy(step_items)
                step_items['oneOf'].remove({'$ref':'#/$defs/Http'})
                del step_items['discriminator']['mapping']['http']
                if screen_only and not screen_reload:
                    step_items['oneOf'].remove({'$ref':'#/$defs/Reload'})
                    del step_items['discriminator']['mapping']['reload']
            screen_actions = ({} if direct_http or linked_lookup else
                              browser_obligations.approved_screen_actions(description,scenario['steps'],initial_names))
            approved_conditions=expected_conditions(scenario,description,ui_interface,screen_actions)
            final_source = len(scenario['steps'])
            final_actions = screen_actions.get(final_source, [])
            public_transition = (browser_obligations.public_transition_outcome(
                scenario, final_actions, requirement['scenarios']) if screen_only else None)
            if public_transition and len(approved_conditions) == 1:
                approved_conditions[0].update(scope='specific', checkpoint_observations=[public_transition])
            else:
                public_transition = None
            setup = (browser_obligations.approved_state_setup(scenario, requirement['scenarios'])
                     if screen_only else None)
            outcomes = []
            if setup:
                state, actions = setup
                screen_actions[1] = actions
                setup_check = browser_obligations.screen_text_observation(state, 1, actions[-1]['name'])
                if final_actions and final_actions[-1]['op'] == 'click' and len(approved_conditions) == 1:
                    outcomes = browser_obligations.state_setup_observations(scenario, state, final_actions[-1]['name'])
                    if outcomes:
                        approved_conditions[0].update(scope='specific', checkpoint_observations=outcomes)
                approved_conditions.append({'condition_index':len(approved_conditions)+1,
                                            'approved_text':scenario['steps'][0], 'scope':'specific',
                                            'checkpoint_observations':[setup_check]})
            approved_clicks.update({source:actions[0]['name'] for source,actions in screen_actions.items()
                                    if actions[0]['op']=='click'})
            public_button=browser_obligations.approved_public_button(scenario,initial_names)
            if public_button and 1 not in approved_clicks:
                approved_clicks[1]=public_button
            if not direct_http and not linked_lookup:
                browser_obligations.link_public_open(screen_actions,scenario,public_button)
            readback=(browser_obligations.approved_editor_readback(description,scenario,approved_clicks)
                      if not linked_lookup else None)
            if readback:
                approved_clicks[len(scenario['steps'])]=readback[1]
            initial_display=(browser_obligations.approved_initial_display(description)
                             if scenario['kind']=='normal' and not linked_lookup else None)
            prefills=browser_obligations.approved_prefills(description,scenario['steps'])
            editor_transitions=browser_obligations.approved_editor_transitions(description,scenario['steps'])
            edit_checkpoints=browser_obligations.approved_edit_checkpoints(
                description,scenario['expected'],screen_actions,editor_transitions)
            managed_observations={source for kind,source in (edit_checkpoints or {}).items() if kind!='buttons'}
            blank_submission=next((row['blank_submission_observation'] for row in approved_conditions
                                   if 'blank_submission_observation' in row), None)
            public_creation=next((row['public_creation_observation'] for row in approved_conditions
                                  if 'public_creation_observation' in row), None)
            submission=blank_submission or public_creation
            if submission:
                managed_observations.add(submission['source_step'])
            retained_edit=next((row['retained_edit_observation'] for row in approved_conditions
                                if 'retained_edit_observation' in row), None)
            if retained_edit:
                managed_observations.update(screen_actions)
            control_names=browser_obligations.approved_control_names(description,scenario['steps'])
            browser_obligations.link_independent_input(screen_actions,control_names,ui_interface)
            # Public response fixtures rewrite the action sequence before observations are expanded.
            structured_names=control_names if not linked_lookup else ()
            query = browser_obligations.storage_query_target(description, [
                step for related in requirement['scenarios'] if related['kind'] == 'normal'
                for step in related['steps']
            ], ui_interface) if allow_storage and scenario['kind'] == 'exception' else None
            requirement['scenarios']=[{key:value for key,value in scenario.items() if key!='requirement_id'}]
            focused_document['content']['requirements']=[requirement]
            entries=[]
            lookup_observation_slots=set()
            collections=[row['collection_observation'] for row in approved_conditions if 'collection_observation' in row]
            setups = {i: action for i, text in enumerate(scenario['steps'], 1)
                      if allow_storage and (action := browser_obligations.storage_setup(text))}
            for i in range(1,len(scenario['steps'])+1):
                actions = screen_actions.get(i)
                default_observation=({'$ref':'#/$defs/Expect'} if actions or screen_observation else
                                     {'anyOf':[{'$ref':'#/$defs/Expect'},{'$ref':'#/$defs/Http'}]})
                observation=browser_obligations.final_observation_schema(approved_conditions,i,default_observation)
                if len(collections)==1 and collections[0]['source_step']==i:
                    observation=browser_obligations.collection_observation_schema(collections[0])
                for row in approved_conditions:
                    empty = row.get('empty_records_observation')
                    if empty and empty['source_step']==i and observation is default_observation:
                        properties={'op':{'type':'string','const':'expect'},
                                    'property':{'type':'string','const':'count'},
                                    'value':{'type':'integer','const':0},
                                    'target':browser_obligations.role_schema(('button',), empty['buttons'])}
                        observation={'type':'object','properties':properties,
                                     'required':list(properties),'additionalProperties':False}
                visible = [browser_obligations.text_observation_schema(row['visible_observation'])
                           for row in approved_conditions if row.get('visible_observation', {}).get('source_step') == i]
                visible.extend(browser_obligations.text_observation_schema(item)
                               for row in approved_conditions
                               for item in row.get('replacement_observations', []) + row.get('checkpoint_observations', [])
                               if item['source_step'] == i)
                if visible and observation is default_observation:
                    observation = visible.pop(0)
                entry={'type':'object','properties':{
                    'source_step':{'type':'integer','const':i},
                    'rationale':{'type':'string','minLength':1,'maxLength':2000},
                    'steps':{'type':'array','maxItems':39,'items':step_items},
                    'observation':observation},
                    'required':['source_step','rationale','steps','observation'],'additionalProperties':False}
                if i in setups:
                    entry['properties']['steps'].update(minItems=1, prefixItems=[{
                        'type':'object', 'properties':{'op': {'type':'string','const':setups[i]}},
                        'required':['op'], 'additionalProperties':False,
                    }])
                elif not linked_lookup and (actions or i in approved_clicks):
                    action = actions[0] if actions else {'op':'click','name':approved_clicks[i]}
                    sequence = [screen_action_schema(item,definitions,initial_names) for item in actions or [action]]
                    entry['properties']['steps'].update(minItems=len(sequence),prefixItems=sequence)
                    expect = {'$ref':'#/$defs/Expect'}
                    if action['op']=='click' and i not in managed_observations:
                        entry['properties']['before_click']={
                            'type':'array','maxItems':39,'items':expect}
                        if action.get('before'):
                            entry['properties']['before_click']['minItems']=1
                            entry['required'].append('before_click')
                    if actions or readback and i==len(scenario['steps']):
                        entry['properties']['steps']['items']=expect
                    if public_transition and i == final_source:
                        entry['properties']['steps'].update(maxItems=len(sequence), items=False)
                    if i in managed_observations:
                        entry['properties']['observation']={'type':'null'}
                        entry['properties']['steps'].update(maxItems=len(sequence),items=False)
                    elif len(sequence)>1:
                        gaps=len(sequence)-1
                        entry['properties']['between_actions']={'type':'array','minItems':gaps,'maxItems':gaps,
                            'items':{'type':'array','maxItems':39,'items':expect}}
                if visible:
                    entry['properties']['after_observation'] = {
                        'type':'array', 'minItems':len(visible), 'maxItems':len(visible), 'items':False,
                        'prefixItems':visible,
                    }
                    entry['required'].append('after_observation')
                if i not in managed_observations and any(
                        row.get('empty_records_observation',{}).get('source_step')==i for row in approved_conditions):
                    text_count={'type':'object','properties':{
                        'op':{'type':'string','const':'expect'},
                        'property':{'type':'string','const':'count'},
                        'value':{'type':'integer','const':0},
                        'target':{'type':'object','properties':{
                            'by':{'type':'string','const':'text'},
                            'value':{'type':'string','minLength':1,'maxLength':500}},
                            'required':['by','value'],'additionalProperties':False}},
                        'required':['op','property','value','target'],'additionalProperties':False}
                    additional=entry['properties'].setdefault('after_observation',{
                        'type':'array','minItems':0,'maxItems':0,'prefixItems':[],'items':False})
                    additional['prefixItems'].append(text_count)
                    additional['minItems']+=1
                    additional['maxItems']+=1
                    if 'after_observation' not in entry['required']:
                        entry['required'].append('after_observation')
                name_count=sum(row['source_step']==i for row in structured_names)
                if name_count:
                    name_position={'type':'integer','minimum':0,'maximum':39}
                    if retained_edit:
                        name_position={'type':'integer','const':1 if i==1 else 0}
                    entry['properties']['name_observations']={
                        'type':'array','minItems':name_count,'maxItems':name_count,
                        'items':{'type':'object','properties':{
                            'after_step':name_position,
                            'target':accessible_target,
                            'within':expected['properties']['within']},
                            'required':['after_step','target'],'additionalProperties':False}}
                    entry['required'].append('name_observations')
                if linked_lookup and observation is default_observation:
                    lookup_observation_slots.add(i)
                entries.append(entry)
            focused={'type':'object','properties':{'id':{'type':'string','const':identifier},
                'procedures':{'type':'array','minItems':len(entries),'maxItems':len(entries),
                              'prefixItems':entries,'items':False}},'required':['id','procedures'],'additionalProperties':False}
            if scenario['kind']=='permission':
                focused['required'].append('access')
                focused['properties']['access']={'type':'string','enum':['public'] if public_creation else ['public','restricted']}
            focus_variants=[focused]
            outcome_schemas={}
            if linked_lookup:
                fixture_fields=definitions['PublicDataFixture']['properties']
                base_fields={'source_step':{'type':'integer','enum':list(range(1,len(entries)+1))},
                             'query':fixture_fields['query']}
                screen_text={'type':'array','minItems':1,'maxItems':8,
                             'items':{'type':'string','minLength':1,'maxLength':500}}
                raw={**base_fields,'screen_text':screen_text,
                     **{name:fixture_fields[name] for name in ('status','body')}}
                if sample_observation:
                    source_text={'type':['string','null'],'minLength':1,'maxLength':500}
                    variants={
                        'observation':{**base_fields,'sample_value':{'type':'number'},'source_text':source_text},
                        'empty':{**base_fields,'sample_value':{'type':'null'},'screen_text':screen_text},
                        'http_error':{**base_fields,'screen_text':screen_text,
                                      'error_status':{'type':'integer','enum':list(official_docs.OBSERVATION_ERRORS)}},
                    }
                else:
                    variants={'scripted':raw}
                if reversed_responses:
                    def response_object(fields):
                        return {'type':'object','properties':fields,'required':list(fields),'additionalProperties':False}
                    earlier=[response_object({'query':base_fields['query'],key:variants[kind][key]})
                             for kind,key in [('observation','sample_value'),('http_error','error_status')]]
                    controls={'inputs':{'type':'array','maxItems':12,'items':{'anyOf':[
                        {'$ref':'#/$defs/Fill'},{'$ref':'#/$defs/Select'}]}},
                              'submit':{'anyOf':[{'$ref':'#/$defs/Click'},{'$ref':'#/$defs/Press'}]}}
                    for response in earlier:
                        response['properties'].update(controls)
                        response['required'].extend(controls)
                    latest=response_object({key:variants['observation'][key]
                                            for key in ('query','sample_value','source_text')})
                    latest['properties'].update(controls)
                    latest['required'].extend(controls)
                    overlap_slots=[i for i,step in enumerate(scenario['steps'],1)
                                   if browser_obligations.reversed_responses(step)]
                    variants={}
                    for kind,response in zip(('earlier_success','earlier_error'),earlier):
                        slots=[i for i in overlap_slots if browser_obligations.earlier_response_outcome(
                            scenario['steps'][i-1]) in (None,kind)]
                        if slots:
                            variants[kind]={'source_step':{'type':'integer','enum':slots},'earlier':response,'latest':latest}
                for entry,approved_step in zip(entries,scenario['steps']):
                    if re.search(r'\b(?:reload|refresh)\w*\b|새로\s*고침|다시\s*(?:열|불러)',approved_step,re.IGNORECASE):
                        continue
                    steps_schema=entry['properties']['steps']
                    items=copy.deepcopy(steps_schema['items'])
                    items['oneOf'].remove({'$ref':'#/$defs/Reload'})
                    del items['discriminator']['mapping']['reload']
                    steps_schema['items']=items
                local_only=copy.deepcopy(focused)
                local_only['required'].append('required_public_data')
                local_only['properties']['required_public_data']={'type':'null'}
                focus_variants.append(local_only)
                for i in lookup_observation_slots:
                    props=entries[i-1]['properties']
                    props['observation']=({'type':'null'} if len(entries)==1 else
                                          {'anyOf':[props['observation'],{'type':'null'}]})
                focused['required'].append('required_public_data')
                response_schemas={kind:{'type':'object','additionalProperties':False,
                                        'required':list(fields),'properties':fields} for kind,fields in variants.items()}
                schemas=list(response_schemas.values())
                focused['properties']['required_public_data']=(schemas[0] if len(schemas)==1 else {'anyOf':schemas})
                outcome_schemas={kind:{**focused,'properties':{**focused['properties'],'required_public_data':response}}
                                 for kind,response in response_schemas.items()}
                outcome_schemas['local']=local_only
                outcome_schemas.setdefault('scripted',local_only)
                if reversed_responses:
                    for entry,step in zip(entries,scenario['steps']):
                        if not browser_obligations.reversed_responses(step):
                            continue
                        entry['properties']['steps']={'type':'array','maxItems':0,'items':False}
                        entry['properties']['observation']={'type':'null'}
                    outcome_schemas={kind:outcome_schemas[kind] for kind in variants}
                    focus_variants=list(outcome_schemas.values())
                elif sample_observation and browser_obligations.explicitly_empty_lookup(scenario['steps']):
                    outcome_schemas={'empty':outcome_schemas['empty']}
                    focus_variants=list(outcome_schemas.values())
            proposal_definitions=definitions
            if structured_names:
                proposal_definitions={**definitions,'Expect':{'anyOf':[variant for variant in variants
                    if variant['properties']['property'].get('enum')!=['accessible_name']]}}
            output={'$defs':proposal_definitions,'anyOf':[*focus_variants,error_schema]}
            feedback=None
            compact_retry=''
            for attempt in range(2):
                payload={'document':focused_document,'scenario_id':identifier,
                    'scenario':scenario,'approved_procedures':approved_procedures,'approved_expected_conditions':approved_conditions,
                    'previous_proposal':feedback}
                if prefills:payload['approved_prefills']=prefills
                if approved_clicks:payload['approved_button_clicks']=approved_clicks
                if screen_actions:payload['approved_screen_actions']=screen_actions
                if initial_display:payload['approved_initial_display']=initial_display
                if readback:payload['approved_readback']={'open':readback[0],'submit':readback[1]}
                if editor_transitions:payload['approved_editor_transitions']=editor_transitions
                if edit_checkpoints:payload['approved_edit_checkpoints']=edit_checkpoints
                if control_names:payload['approved_control_names']=control_names
                instructions=EDIT_CHECKPOINTS if edit_checkpoints else SUBMISSION_CHECKPOINT if submission else ''
                if retained_edit:
                    instructions=RETAINED_EDIT_CHECKPOINT
                if screen_only:
                    instructions += STATIC_SCREEN
                if any('screen_checkpoints' in condition for condition in approved_conditions):
                    instructions += SCREEN_CHECKPOINTS
                if feedback and 'procedure_counts' in feedback:
                    instructions += OVERSIZED_PROPOSAL
                try:
                    answer=request('proposal',proposal_prompt+instructions+compact_retry,payload,output)
                    if set(answer)=={'error'} and isinstance(answer['error'],str):
                        raise model.ModelError('unsupported_browser_verification: '+answer['error'][:2000])
                    bound=answer
                    if linked_lookup:
                        if 'required_public_data' not in answer:
                            raise ValueError('Declare required_public_data for the approved browser lookup')
                        if reversed_responses and not (
                                isinstance(answer['required_public_data'],dict)
                                and {'earlier','latest'} <= answer['required_public_data'].keys()):
                            raise ValueError('Model both the earlier held response and the latest response')
                        bound=bind_required_public_data(answer,sample_observation,lookup_observation_slots,
                                                        approved_expected=scenario['expected'],description=description)
                    proposal=expand_observations(bound,structured_names,approved_clicks if not linked_lookup else {},
                                                 screen_actions,managed_observations)
                    findings = browser_obligations.screen_action_findings(screen_actions,proposal['procedures'])
                    if findings:raise ReviewFindings(findings)
                    if public_transition:
                        steps = proposal['procedures'][-1]['steps']
                        if len(steps) < 2 or steps[-2]['op'] != 'click':
                            raise ValueError('Observe the approved public transition directly after its click.')
                    browser_obligations.align_editable_observations(
                        control_names, proposal['procedures'], description, ui_interface, approved_clicks.get(1))
                    browser_obligations.require_initial_display(initial_display,proposal['procedures'])
                    browser_obligations.add_checkpoint_controls(approved_conditions, proposal['procedures'])
                    if outcomes:
                        steps = proposal['procedures'][-1]['steps']
                        index = next(i for i in reversed(range(len(steps))) if steps[i]['op'] != 'expect')
                        click = steps[index]
                        steps.insert(index, {**click, 'op':'expect', 'property':'enabled', 'value':True})
                    browser_obligations.observe_editor_readback(
                        description, scenario, proposal['procedures'], readback)
                    for prefill in prefills:
                        index = prefill['source_step'] - 1
                        steps = proposal['procedures'][index]['steps']
                        if browser_obligations.observes_prefill(prefill, steps):
                            browser_obligations.observe_editor_button(description, scenario['steps'][index], prefill, steps)
                    for transition in editor_transitions:
                        browser_obligations.observe_editor_transition(
                            transition, proposal['procedures'][transition['source_step']-1]['steps'])
                    browser_obligations.observe_persisted_replacement(
                        description, scenario['steps'], proposal['procedures'], editor_transitions,
                        creation_visible=bool(re.search(
                            r'\bthe original (?:name|title|value|label) (?:appears|is visible) after creation\b',
                            scenario['expected'],re.I)),checkpoints=edit_checkpoints)
                    if submission:
                        steps=proposal['procedures'][submission['source_step']-1]['steps']
                        checks=(browser_obligations.blank_submission_checks(blank_submission) if blank_submission
                                else browser_obligations.public_creation_checks(steps))
                        steps.extend(checks)
                    if retained_edit:
                        browser_obligations.observe_retained_edit(retained_edit,proposal['procedures'])
                    for condition in approved_conditions:
                        if 'retained_display_observation' in condition:
                            browser_obligations.observe_retained_display(
                                condition['retained_display_observation'], proposal['procedures'])
                    case=compile_case(proposal,identifier,scenario)
                    if screen_only and any(step['op']=='http' for step in case['steps']):
                        raise ValueError('Static screen verification requires browser actions and screen observations')
                    if screen_only and not screen_reload and any(step['op']=='reload' for step in case['steps']):
                        raise ValueError('Use reload only for an approved refresh or reopening condition')
                    if initial_names is not None:
                        for step in case['steps']:
                            target=step.get('target',{})
                            if target.get('bind')=='initial' and target['name'] not in initial_names:
                                raise ValueError('Initial button name is not in the executed initial interface; use an observed initial name or a current lookup')
                    partial={'content':{'requirements':[{'id':scenario['requirement_id'],'scenarios':[scenario]}]}}
                    observed_lookup=any(step['op']=='public_data_observe' for step in case['steps'])
                    browser_plan.validate({'schema_version':6,'cases':[{**case,'id':scenario['requirement_id']+':1'}]},
                                          partial,allow_storage=allow_storage,public_data=public_data,
                                          require_public_data=linked_lookup and observed_lookup)
                    missing = set(observation_findings(approved_conditions,proposal))
                    findings=[{'condition_index':row['condition_index'],'status':'missing',
                            'reason':('After reload, count zero instances of the clicked per-record button and the previously visible record text.'
                                      if 'empty_records_observation' in row else
                                      'Observe both the new text and absence of the old text after the approved action.'
                                      if 'replacement_observations' in row else
                                      'Keep the approved message in after_observation, after submitting. '
                                      'Remove it from before_click or between_actions. Keep the item count after submission.'
                                      if 'collection_observation' in row and row.get('visible_observation',{}).get('after_button')
                                      and browser_obligations.premature_visibility(row['visible_observation'],proposal['procedures']) else
                                      'Observe the scoped item count after the approved action. Remove any zero count of the collection itself, including by its observed label.'
                                      if 'collection_observation' in row else
                                      'Use the approved observation at its required time and keep the same observed scope for related checks.')}
                            for row in approved_conditions if row['condition_index'] in missing]
                    findings.extend({'source_step':row['source_step'],'status':'missing',
                        'reason':'Observe the approved prefilled input value after opening the editor and before filling the input.'}
                        for row in prefills if not browser_obligations.observes_prefill(
                            row,proposal['procedures'][row['source_step']-1]['steps']))
                    findings.extend(control_name_findings(control_names, proposal))
                    findings.extend(browser_obligations.procedure_findings(
                        scenario, description, proposal['procedures'], approved_clicks, control_names, ui_interface))
                    if findings:raise ReviewFindings(findings)
                    review_conditions=None
                    if (submission or retained_edit or edit_checkpoints and 'delete' in edit_checkpoints
                            or any('screen_checkpoints' in row or 'checkpoint_observations' in row for row in approved_conditions)):
                        review_conditions=link_managed_evidence(approved_conditions,proposal['procedures'],managed_observations)
                    review_payload={'document':focused_document,'scenario_id':identifier,
                        'scenario':scenario,'approved_procedures':approved_procedures,
                        'approved_expected_conditions':review_conditions or approved_conditions,'case':review_case(proposal)}
                    if control_names:review_payload['approved_control_names']=control_names
                    review=request('review',review_prompt+(REQUIRED_OBSERVATIONS if review_conditions else '')+compact_retry,review_payload,
                        review_schema(proposal,scenario,outcome_schemas,review_conditions or approved_conditions))
                    if linked_lookup:
                        outcome=review.get('public_data_outcome')
                        if not isinstance(outcome,str) or outcome not in outcome_schemas:
                            raise ValueError('Content review must classify the approved public response')
                        if outcome!=public_data_outcome(answer['required_public_data'],observed_lookup):
                            output={**output,'anyOf':[outcome_schemas[outcome],error_schema]}
                            raise ValueError(f'Match required_public_data to the approved scenario outcome {outcome}. '
                                             'Exercise the browser request and observe only the approved screen result.')
                        review={key:value for key,value in review.items() if key!='public_data_outcome'}
                    validate_review(review,proposal,scenario,approved_conditions,control_names)
                    if setups and query:
                        browser_obligations.storage_readback(case, approved_conditions, query)
                        browser_plan.validate({'schema_version':6,'cases':[{**case,'id':scenario['requirement_id']+':1'}]},
                                              partial, allow_storage=allow_storage,public_data=public_data)
                except model.ModelError as error:
                    if attempt or str(error)!='response_truncated':
                        raise
                    compact_retry=TRUNCATED_RESPONSE
                    continue
                except ValueError as error:
                    if attempt==1:raise
                    if isinstance(error, OversizedProposal):
                        feedback={'error':str(error),'procedure_counts':error.procedure_counts}
                        continue
                    feedback={'case':answer,'error':str(error)[:4000]}
                    if reversed_responses and isinstance(error, UngroundedSource):
                        phrases=dict.fromkeys(browser_obligations.approved_display_phrases(scenario['expected'])
                                              +browser_obligations.approved_display_phrases(description))
                        if phrases:
                            for variant in variants.values():
                                variant['latest']['properties']['source_text']={'enum':[None,*phrases]}
                    if isinstance(error, ReviewFindings):
                        feedback['findings']=error.findings
                        feedback['error']='Address each listed review finding against the approval.'
                    continue
                cases.append(case)
                break
        return browser_plan.validate({'schema_version':6,'cases':cases},document,allow_storage=allow_storage,
                                     public_data=public_data,require_public_data=True)
    except ValueError as error:
        raise model.ModelError('invalid_browser_plan: '+str(error)[:2000]) from None


class UngroundedSource(ValueError):
    pass


def public_data_outcome(fixture, observed_lookup):
    if not observed_lookup:
        return 'local'
    if fixture and 'earlier' in fixture:
        return 'earlier_error' if 'error_status' in fixture['earlier'] else 'earlier_success'
    if fixture and 'sample_value' in fixture:
        return 'empty' if fixture['sample_value'] is None else 'observation'
    if fixture and 'error_status' in fixture:
        return 'http_error'
    return 'scripted'


def bind_required_public_data(answer,sample_observation=False,lookup_observation_slots=(), *,
                              approved_expected='',description=''):
    fixture=answer.get('required_public_data')
    if 'required_public_data' in answer and fixture is None:
        return {key:value for key,value in answer.items() if key!='required_public_data'}
    procedures=answer.get('procedures')
    if sample_observation and isinstance(fixture,dict) and 'earlier' in fixture:
        if (type(fixture.get('source_step')) is not int or not isinstance(procedures,list)
                or not 1<=fixture['source_step']<=len(procedures)):
            raise ValueError('Identify the procedure that submits both lookups')
        index=fixture['source_step']-1
        block=procedures[index]
        earlier,latest=fixture['earlier'],fixture['latest']
        if block['steps'] or block['observation'] is not None:
            raise ValueError('Declare lookup actions in each response and use a null observation')
        for response in (earlier,latest):
            if (response['submit']['op'] not in ('click','press') or
                    any(step['op'] not in ('fill','select') for step in response['inputs'])):
                raise ValueError('Provide inputs and one submit action for each lookup')
        source=latest['source_text']
        if source is not None and not any(source in text for text in (description,approved_expected)):
            raise UngroundedSource('Copy the displayed source name verbatim from the approved requirement or expected result')
        if earlier['query']==latest['query'] or earlier.get('sample_value')==latest['sample_value']:
            raise ValueError('Use distinguishable lookup inputs and response values')
        held={'op':'public_data_fixture','fixture':19,'hold':True,'query':earlier['query']}
        if 'error_status' in earlier:
            status=earlier['error_status']
            held.update(status=status,body=json.dumps({'error':official_docs.OBSERVATION_ERRORS[status]}))
        else:
            held.update(status=200,body=json.dumps(official_docs.observation_fixture(earlier['query'],earlier['sample_value'])))
        blocks=list(procedures)
        blocks[index]={**block,'steps':[*latest['inputs'],latest['submit']]}
        bound=bind_required_public_data({**answer,'procedures':blocks,'required_public_data':{
            **{key:latest[key] for key in ('query','sample_value','source_text')},'source_step':index+1}},True,lookup_observation_slots,
            approved_expected=approved_expected,description=description)
        result=bound['procedures'][index]
        checks=[result['observation'],*result['after_observation']]
        result['steps']=[held,*earlier['inputs'],earlier['submit'],{'op':'public_data_observe','fixture':19},
                         *result['steps'],*checks,{'op':'public_data_release','fixture':19}]
        return bound
    typed=sample_observation and isinstance(fixture,dict) and 'sample_value' in fixture
    typed_error=sample_observation and isinstance(fixture,dict) and 'error_status' in fixture
    has_sample=typed and fixture['sample_value'] is not None
    if typed:
        response_fields={'sample_value','source_text'} if has_sample else {'sample_value','screen_text'}
    elif typed_error:
        response_fields={'error_status','screen_text'}
    else:
        response_fields={'status','body','screen_text'}
    if (not isinstance(fixture,dict) or set(fixture)!={'source_step','query'}|response_fields
            or not isinstance(procedures,list) or type(fixture['source_step']) is not int
            or not 1<=fixture['source_step']<=len(procedures)):
        raise ValueError('Identify the approved lookup procedure and its required_public_data fixture with screen_text')
    index=fixture['source_step']-1
    block=procedures[index]
    if (not isinstance(block,dict) or not isinstance(block.get('steps'),list)
            or not any(isinstance(step,dict) and step.get('op') in ('click','press') for step in block['steps'])):
        raise ValueError('The required_public_data procedure must perform the lookup')
    last_trigger=max(i for i,step in enumerate(block['steps'])
                     if isinstance(step,dict) and step.get('op') in ('click','press'))
    if any(isinstance(step,dict) and step.get('op')=='reload' for step in block['steps'][last_trigger+1:]):
        raise ValueError('Observe the public response before reloading the page')
    setup={'op':'public_data_fixture','fixture':20,'hold':False,'query':fixture['query']}
    observe={'op':'public_data_observe','fixture':20}
    if has_sample:
        value,source_text=fixture['sample_value'],fixture['source_text']
        if source_text is not None and (not isinstance(source_text,str) or not source_text.strip() or len(source_text)>500):
            raise ValueError('Provide a visible source name in required_public_data.source_text')
        setup.update(status=200,body=json.dumps(official_docs.observation_fixture(setup['query'],value)))
        texts=[format(value,'.15g') if type(value) is float else str(value)]
        if source_text is not None:texts.append(source_text)
    else:
        texts=fixture['screen_text']
        if (not isinstance(texts,list) or not 1<=len(texts)<=8
                or any(not isinstance(value,str) or not value.strip() or len(value)>500 for value in texts)
                or len({' '.join(value.split()) for value in texts})!=len(texts)):
            raise ValueError('Provide distinct visible texts for the outcomes in required_public_data.screen_text')
        if typed:
            setup.update(status=200,body=json.dumps(official_docs.observation_fixture(setup['query'],None)))
        elif typed_error:
            status=fixture['error_status']
            if type(status) is not int or status not in official_docs.OBSERVATION_ERRORS:
                raise ValueError('Use a documented public data error status')
            setup.update(status=status,body=json.dumps({'error':official_docs.OBSERVATION_ERRORS[status]}))
        else:
            setup.update(status=fixture['status'],body=fixture['body'])
    literals=dict.fromkeys(browser_obligations.public_result_literal(value,approved_expected,description)
                          for value in texts)
    checks=[{'op':'expect','target':{'by':'text_fragment','value':value},'property':'visible','value':True}
            for value in literals]
    observation=block.get('observation')
    if fixture['source_step'] in lookup_observation_slots and observation is not None:
        raise ValueError('Use null as the lookup observation; required_public_data supplies the visible result checks')
    if observation is None:
        observation=checks.pop(0)
    procedures=[*procedures]
    additional=block.get('after_observation',[])
    if not isinstance(additional,list):
        raise ValueError('The lookup procedure needs an array of additional observations')
    steps=[]
    for step in block['steps']:
        if (isinstance(step,dict) and step.get('op')=='expect' and step.get('property')=='visible'
                and step.get('value') is True and isinstance(step.get('target'),dict) and step['target'].get('by')=='text'):
            target=step['target']
            literal=browser_obligations.public_result_literal(target.get('value'),approved_expected,description)
            if literal!=target.get('value') and literal in literals:
                step={**step,'target':{**target,'value':literal}}
        steps.append(step)
    procedures[index]={**block,'steps':[setup,*steps,observe],'observation':observation,
                       'after_observation':[*checks,*additional]}
    return {**{key:value for key,value in answer.items() if key!='required_public_data'},'procedures':procedures}


def expand_observations(answer,control_names=(),approved_clicks=None,screen_actions=None,managed_observations=()):
    """Put approved-name and end-of-procedure observations in execution order."""
    if not isinstance(answer.get('procedures'), list):
        raise ValueError('The browser proposal needs an ordered list of procedures')
    procedures = []
    for index, block in enumerate(answer['procedures'], 1):
        if (not isinstance(block, dict) or set(block) - {'after_observation','name_observations','before_click','between_actions'} != {'source_step', 'rationale', 'steps', 'observation'}
                or not isinstance(block['steps'], list)):
            raise ValueError(f'Procedure {index} needs an observation field with its final expect or http check')
        final = block['observation']
        additional = block.get('after_observation', [])
        if not isinstance(additional, list) or any(not isinstance(step, dict) or step.get('op') != 'expect'
                                                   for step in additional):
            raise ValueError(f'Procedure {index} requires expect checks for its additional observations')
        steps = block['steps']
        leading = block.get('before_click', [])
        if index in managed_observations:
            if (final is not None or leading or additional or 'between_actions' in block
                    or any(isinstance(step,dict) and step.get('op')=='expect' for step in steps)):
                raise ValueError(f'Procedure {index} uses compiler-managed observations. Submit only its actions and null observation.')
        elif not isinstance(final,dict) or final.get('op') not in ('expect','http'):
            raise ValueError(f'Procedure {index} needs an observation field with its final expect or http check')
        if 'before_click' in block and (
                not (approved_clicks or {}).get(index)
                or not steps or not browser_obligations.clicks_button(steps[0],approved_clicks[index])
                or not isinstance(leading,list)
                or any(not isinstance(step,dict) or step.get('op')!='expect' for step in leading)):
            raise ValueError(f'Procedure {index} allows only observations before its approved opening click')
        insertions = {}
        if 'name_observations' in block:
            names = [row['value'] for row in control_names if row['source_step']==index]
            checks = block['name_observations']
            if not names or not isinstance(checks,list) or len(checks)!=len(names):
                raise ValueError(f'Procedure {index} needs one name observation per approved name')
            for name, check in zip(names,checks):
                if (not isinstance(check,dict) or set(check)-{'within'}!={'after_step','target'}
                        or type(check['after_step']) is not int or not 0<=check['after_step']<=len(steps)):
                    raise ValueError(f'Procedure {index} name observation needs a position within its steps')
                observation={'op':'expect','property':'accessible_name','value':name,'target':check['target']}
                if check.get('within') is not None:
                    observation['within']=check['within']
                insertions.setdefault(check['after_step'],[]).append(observation)
        if 'between_actions' in block:
            count = len((screen_actions or {}).get(index, ()))
            gaps = block['between_actions']
            if (count < 2 or len(steps) < count or not isinstance(gaps,list) or len(gaps) != count-1
                    or any(not isinstance(gap,list) or any(
                        not isinstance(step,dict) or step.get('op') != 'expect' for step in gap) for gap in gaps)):
                raise ValueError(f'Procedure {index} needs observations in the gaps between approved actions')
            for position, gap in enumerate(gaps,1):
                insertions.setdefault(position,[]).extend(gap)
        if insertions:
            steps = [*insertions.get(0,[])]
            for position, step in enumerate(block['steps'],1):
                steps.extend((step,*insertions.get(position,[])))
        procedures.append({'source_step': block['source_step'], 'rationale': block['rationale'],
                           'steps': [*leading, *steps, *([final] if final is not None else []), *additional]})
    return {**answer, 'procedures': procedures}


def review_schema(proposal,scenario,public_data_outcomes=(),approved_conditions=None):
    entries=[]
    references=[]
    for block in proposal['procedures']:
        indices=[i for i,s in enumerate(block['steps'],1) if s['op'] in ('expect','http')]
        references.append({'type':'object','properties':{
            'source_step':{'type':'integer','const':block['source_step']},
            'step_index':{'type':'integer','enum':indices}},
            'required':['source_step','step_index'],'additionalProperties':False})
        entries.append({'type':'object','properties':{
            'source_step':{'type':'integer','const':block['source_step']},
            'status':{'type':'string','enum':['covered','missing','contradictory']},
            'checked_steps':{'type':'array','maxItems':40,'items':{'type':'integer',
                'enum':[i for i,s in enumerate(block['steps'],1) if s['op'] in ('expect','http')]}},
            'reason':{'type':'string','minLength':1,'maxLength':2000}},
            'required':['source_step','status','checked_steps','reason'],'additionalProperties':False})
    condition={'type':'object','properties':{
        'condition_index':{'type':'integer'},
        'scope':{'type':'string','enum':['specific','throughout']},
        'status':{'type':'string','enum':['covered','missing','contradictory']},
        'reason':{'type':'string','minLength':1,'maxLength':2000},
        'observations':{'type':'array','maxItems':40,'items':{'anyOf':references}}},
        'required':['condition_index','scope','status','reason','observations'],'additionalProperties':False}
    conditions=[]
    for row in expected_conditions(scenario) if approved_conditions is None else approved_conditions:
        entry=copy.deepcopy(condition)
        entry['properties']['condition_index']={'type':'integer','const':row['condition_index']}
        if 'scope' in row:
            entry['properties']['scope']={'type':'string','const':row['scope']}
        if required := row.get('required_observations'):
            covered=copy.deepcopy(entry)
            covered['properties']['status']={'type':'string','const':'covered'}
            covered['properties']['observations'].update(minItems=len(required),prefixItems=[
                {'type':'object','properties':{key:{'type':'integer','const':value} for key,value in ref.items()},
                 'required':['source_step','step_index'],'additionalProperties':False} for ref in required])
            entry['properties']['status']['enum']=['missing','contradictory']
            entry={'anyOf':[covered,entry]}
        conditions.append(entry)
    result={'type':'object','properties':{'procedures':{'type':'array','minItems':len(entries),'maxItems':len(entries),
        'prefixItems':entries,'items':False},'expected_conditions':{'type':'array','minItems':len(conditions),
            'maxItems':len(conditions),'prefixItems':conditions,'items':False}},
        'required':['procedures','expected_conditions'],'additionalProperties':False}
    if public_data_outcomes:
        result['properties']['public_data_outcome']={'type':'string','enum':list(public_data_outcomes)}
        result['required'].append('public_data_outcome')
    return result


def initial_button_names(ui_interface):
    return sorted({c['aria_label'] or c['label'] or c['visible_text'] for c in ui_interface['controls']
                   if c['role']=='button' and (c['aria_label'] or c['label'] or c['visible_text'])})


def expected_conditions(scenario,description='',ui_interface=None,screen_actions=None):
    # Preserve approval text even when a direct negative observation can be derived.
    parts=[text.strip() for text in re.split(r'(?<=[.!?。！？;；])\s+|\n+',scenario['expected']) if text.strip()]
    if not 1<=len(parts)<=100:raise ValueError('Expected result exceeds the bounded review partition limit')
    if retained := browser_obligations.approved_retained_edit(scenario,description,screen_actions or {}):
        return [{'condition_index':1,'approved_text':scenario['expected'],'scope':'specific',
                 'retained_edit_observation':retained}]
    if len(parts)==1:
        actions=(screen_actions or {}).get(1, [])
        condition={'condition_index':1,'approved_text':parts[0],'scope':'specific'}
        if blank := browser_obligations.approved_blank_submission(scenario,description,actions):
            return [{**condition,'blank_submission_observation':blank}]
        if creation := browser_obligations.approved_public_creation(scenario,actions):
            return [{**condition,'public_creation_observation':creation}]
    conditions=[]
    for index, text in enumerate(parts, 1):
        condition={'condition_index':index,'approved_text':text}
        if checkpoints := browser_obligations.screen_checkpoints(text):
            condition.update(scope='specific', screen_checkpoints=checkpoints)
        if browser_obligations.explicitly_event_scoped(text):
            condition['scope']='specific'
        collection = browser_obligations.empty_collection(text,scenario['steps'],description)
        visibility_text = re.split(r'\s+and\s+',text,maxsplit=1,flags=re.I)[0] if collection else text
        observations = {
            'negative_observation': browser_obligations.from_approval(text,scenario['steps']),
            'collection_observation': collection,
            'visible_observation': browser_obligations.explicit_visibility(
                visibility_text,scenario['steps'],description,screen_actions),
        }
        for kind, obligation in observations.items():
            if obligation is not None:
                obligation['within_roles'] = browser_interface.observation_roles(obligation['within_roles'], ui_interface)
                scope = browser_interface.unique_region(obligation['within_roles'], ui_interface)
                if kind == 'collection_observation' and not obligation['row_buttons'] and scope is None:
                    continue
                if scope is not None:
                    obligation['observed_scope'] = scope
                    if kind == 'collection_observation':
                        label = browser_interface.unique_region_label(scope, ui_interface)
                        if label:
                            obligation['observed_label'] = label
                condition[kind] = obligation
        if 'collection_observation' in condition and 'visible_observation' in condition:
            source = collection['source_step']
            actions = (screen_actions or {}).get(source, [])
            if [action['op'] for action in actions] == ['fill','click'] and actions[0]['value'] == '':
                condition['visible_observation']['after_button'] = actions[1]['name']
        replacement = browser_obligations.replacement_observations(text,screen_actions or {})
        if replacement:
            condition['scope']='specific'
            condition['replacement_observations']=replacement
        empty_records = browser_obligations.empty_records_after_reload(text,scenario['steps'],description)
        if empty_records is not None:
            condition['empty_records_observation'] = empty_records
        retained = browser_obligations.retained_display(text,scenario['steps'],description)
        if retained is not None:
            condition['scope']='specific'
            condition['retained_display_observation'] = retained
        conditions.append(condition)
    for condition in list(conditions):
        if 'screen_checkpoints' in condition:
            for text, checkpoints in browser_obligations.checkpoint_controls(description, condition['screen_checkpoints']):
                conditions.append({'condition_index':len(conditions)+1,'approved_text':text,
                                   'scope':'specific','screen_checkpoints':checkpoints})
    return conditions


def observes_condition(condition,procedures,references):
    if 'screen_checkpoints' in condition:
        return bool(browser_obligations.screen_checkpoint_references(condition['screen_checkpoints'],procedures,references))
    if 'checkpoint_observations' in condition:
        return all(browser_obligations.has_observation(item, procedures, references)
                   for item in condition['checkpoint_observations'])
    if 'retained_edit_observation' in condition:
        return bool(browser_obligations.retained_edit_references(condition['retained_edit_observation'],procedures,references))
    if 'blank_submission_observation' in condition:
        return bool(browser_obligations.submission_references(
            condition['blank_submission_observation'],procedures,references,blank=True))
    if 'public_creation_observation' in condition:
        return bool(browser_obligations.submission_references(
            condition['public_creation_observation'],procedures,references,blank=False))
    if 'replacement_observations' in condition:
        return all(browser_obligations.has_observation(item,procedures,references)
                   for item in condition['replacement_observations'])
    if 'retained_display_observation' in condition:
        return browser_obligations.observes_retained_display(
            condition['retained_display_observation'],procedures,references)
    if 'empty_records_observation' in condition:
        return browser_obligations.observes_empty_records(condition['empty_records_observation'],procedures,references)
    if 'collection_observation' in condition:
        obligation=condition['collection_observation']
        steps=procedures[obligation['source_step']-1]['steps']
        if not any(ref['source_step']==obligation['source_step']
                   and browser_obligations.observes_empty_after_action(obligation,steps,ref['step_index']-1)
                   for ref in references):
            return False
    if 'visible_observation' in condition:
        observation = condition['visible_observation']
        return (not ('collection_observation' in condition and
                     browser_obligations.premature_visibility(observation,procedures))
                and browser_obligations.has_observation(observation,procedures,references))
    negative = condition.get('negative_observation', {})
    if 'observed_scope' in negative:
        return browser_obligations.has_observation(negative,procedures,references)
    return True


def observation_findings(conditions,proposal):
    procedures=proposal['procedures']
    references=[{'source_step':source,'step_index':index}
                for source,block in enumerate(procedures,1) for index,step in enumerate(block['steps'],1)
                if step['op']=='expect']
    return [row['condition_index'] for row in conditions if not observes_condition(row,procedures,references)]


def link_managed_evidence(conditions,procedures,managed_sources):
    references=[{'source_step':source,'step_index':i}
                for source,block in enumerate(procedures,1) if source in managed_sources
                for i,step in enumerate(block['steps'],1) if step['op']=='expect']
    linked=[]
    for row in conditions:
        evidence=[]
        if 'screen_checkpoints' in row or 'checkpoint_observations' in row:
            all_expectations = [{'source_step': block['source_step'], 'step_index': i}
                                for block in procedures for i, step in enumerate(block['steps'], 1)
                                if step['op'] == 'expect']
            if checkpoints := row.get('screen_checkpoints'):
                evidence = browser_obligations.screen_checkpoint_references(checkpoints, procedures, all_expectations)
            else:
                evidence = [next(ref for ref in all_expectations
                                 if browser_obligations.has_observation(item, procedures, [ref]))
                            for item in row['checkpoint_observations']]
        elif blank := row.get('blank_submission_observation'):
            evidence=browser_obligations.submission_references(blank,procedures,references,blank=True)
        elif creation := row.get('public_creation_observation'):
            evidence=browser_obligations.submission_references(creation,procedures,references,blank=False)
        elif retained := row.get('retained_edit_observation'):
            evidence=browser_obligations.retained_edit_references(retained,procedures,references)
        elif obligation := row.get('empty_records_observation'):
            evidence=browser_obligations.empty_record_references(obligation,procedures,references)
        linked.append({**row,'required_observations':evidence} if evidence else row)
    return linked


def review_case(proposal):
    result=copy.deepcopy(proposal)
    for block in result['procedures']:
        block['steps']=[{'step_index':i,**complete_step(step)} for i,step in enumerate(block['steps'],1)]
    return result


class ReviewFindings(ValueError):
    def __init__(self, rows):
        # Bound the prose, while retaining every approved procedure/condition reference.
        reason_limit = 4000 // len(rows)
        self.findings = []
        for row in rows:
            reference = 'source_step' if 'source_step' in row else 'condition_index'
            self.findings.append({reference: row[reference], 'status': row['status'],
                                  'reason': row['reason'][:reason_limit]})
        super().__init__('Content review: ' + json.dumps(self.findings, ensure_ascii=False))


def control_name_findings(obligations, proposal, reviewed_procedures=None):
    findings = []
    for obligation in obligations:
        source = obligation['source_step']
        steps = proposal['procedures'][source - 1]['steps']
        cited = (range(1, len(steps) + 1) if reviewed_procedures is None
                 else reviewed_procedures[source - 1]['checked_steps'])
        if not browser_obligations.observes_control_name(obligation, steps, cited):
            name = json.dumps(obligation['value'], ensure_ascii=False)
            findings.append({'source_step': source, 'status': 'missing',
                             'reason': f'Observe and cite accessible_name {name} in this procedure. '
                                       'Use the same role and optional region for the observation and related actions.'})
    return findings


def validate_review(review,proposal,scenario,approved_conditions=None,control_names=()):
    if set(review)!={'procedures','expected_conditions'} or not isinstance(review['procedures'],list) or len(review['procedures'])!=len(proposal['procedures']):
        raise ValueError('Every approved procedure needs a content review')
    problems=[]
    for row,block in zip(review['procedures'],proposal['procedures']):
        if (not isinstance(row,dict) or set(row)!={'source_step','status','checked_steps','reason'}
                or type(row['source_step']) is not int or row['source_step']!=block['source_step']
                or row['status'] not in ('covered','missing','contradictory')
                or not isinstance(row['reason'],str) or not row['reason'].strip() or len(row['reason'])>2000
                or not isinstance(row['checked_steps'],list) or len(row['checked_steps'])>40
                or any(type(i) is not int or not 1<=i<=len(block['steps']) for i in row['checked_steps'])):
            raise ValueError('Invalid procedure review or nonexistent evidence reference')
        if row['status']!='covered':problems.append(row)
        elif not any(block['steps'][i-1]['op'] in ('expect','http') for i in row['checked_steps']):
            raise ValueError('Covered review must cite actual expected observations, not only IDs or actions')
    problems.extend(control_name_findings(control_names, proposal, review['procedures']))
    conditions=review['expected_conditions']
    if approved_conditions is None:approved_conditions=expected_conditions(scenario)
    if not isinstance(conditions,list) or len(conditions)!=len(approved_conditions):
        raise ValueError('Every expected condition needs a content review')
    for approved,row in zip(approved_conditions,conditions):
        if (not isinstance(row,dict) or set(row)!={'condition_index','scope','status','reason','observations'}
                or type(row['condition_index']) is not int or row['condition_index']!=approved['condition_index']
                or row['scope'] not in ('specific','throughout')
                or row['status'] not in ('covered','missing','contradictory')
                or not isinstance(row['reason'],str) or not row['reason'].strip() or len(row['reason'])>2000
                or not isinstance(row['observations'],list) or len(row['observations'])>40):
            raise ValueError('Invalid expected condition review')
        for ref in row['observations']:
            if (not isinstance(ref,dict) or set(ref)!={'source_step','step_index'}
                    or type(ref['source_step']) is not int or not 1<=ref['source_step']<=len(proposal['procedures'])
                    or type(ref['step_index']) is not int):
                raise ValueError('Invalid expected condition observation reference')
            block=proposal['procedures'][ref['source_step']-1]['steps'];index=ref['step_index']
            if not 1<=index<=len(block) or block[index-1]['op'] not in ('expect','http'):
                raise ValueError('Expected conditions must cite actual expected observations')
        if row['status']!='covered':problems.append(row)
        elif 'scope' in approved and row['scope']!=approved['scope']:
            problems.append({'condition_index':row['condition_index'],'status':'contradictory',
                             'reason':'Cite the observations at the explicitly approved event checkpoints.'})
        elif not row['observations']:
            problems.append({'condition_index':row['condition_index'],'status':'missing',
                             'reason':'Add an observation that directly checks this approved outcome at its stated time.'})
        else:
            obligation=approved.get('negative_observation')
            if not observes_condition(approved,proposal['procedures'],row['observations']):
                problems.append({'condition_index':row['condition_index'],'status':'missing',
                                 'reason':'Cite each required screen observation at the approved checkpoint.'})
            elif obligation and not browser_obligations.has_observation(obligation,proposal['procedures'],row['observations']):
                problems.append({'condition_index':row['condition_index'],'status':'missing',
                                 'reason':'Cite the approved negative observation with its exact target, expected value, scope and timing. Observe earlier visibility when the approval establishes it.'})
            elif row['scope']=='throughout':
                try:
                    validate_throughout(row,proposal)
                except ValueError as error:
                    problems.append({'condition_index':row['condition_index'],'status':'missing','reason':str(error)})
    if problems:raise ReviewFindings(problems)


def validate_throughout(condition,proposal):
    steps=[step for block in proposal['procedures'] for step in block['steps']]
    templates=[proposal['procedures'][r['source_step']-1]['steps'][r['step_index']-1] for r in condition['observations']]
    if any(s['op']!='expect' for s in templates):raise ValueError('Throughout conditions require constant UI observations')
    boundaries=[i for i,s in enumerate(steps) if s['op']!='expect']
    intervals=list(zip([-1]+boundaries,boundaries+[len(steps)]))
    def observation_key(step):
        return verification_plan.digest(browser_plan.Expect.model_validate(complete_step(step)).model_dump())
    for template in templates:
        key=observation_key(template)
        missing=[i for i,(start,end) in enumerate(intervals) if not any(
            observation_key(s)==key for s in steps[start+1:end])]
        if missing:raise ValueError(f'Throughout condition {condition["condition_index"]} lacks the same observation in initial/after-action intervals {missing}')


def complete_step(step):
    if (isinstance(step,dict) and step.get('op')=='expect' and step.get('property')=='text'
            and isinstance(step.get('target'),dict) and step['target'].get('by')=='text' and 'value' not in step):
        return {**step,'value':step['target'].get('value')}
    return step


def validate_control_lookups(steps):
    """Check lookups in one screen interval, including the action about to change it."""
    start = 0
    for end in range(len(steps) + 1):
        if end < len(steps) and steps[end]['op'] == 'expect':
            continue
        for index in range(start, end):
            observation = steps[index]
            anchor = observation['target']
            if observation['property'] != 'accessible_name' or 'checked' in anchor:
                continue
            roles = browser_obligations.EDITABLE_ROLES if anchor['by'] == 'input' else (anchor['value'],)
            for position in range(start, min(end + 1, len(steps))):
                step = steps[position]
                target = step.get('target', {})
                if (target.get('by') != 'role' or target.get('value') not in roles
                        or 'name' not in target or step.get('within') != observation.get('within')):
                    continue
                # Negative visibility and zero counts may deliberately query a different name.
                if step['op'] == 'expect' and (
                        step['property'] in ('visible', 'present', 'count') and not step['value']):
                    continue
                raise ValueError(f'Browser step {position + 1} uses a name filter on the control checked '
                                 f'at step {index + 1}. Reuse the observation target and scope without a name filter.')
        start = end + 1


class OversizedProposal(ValueError):
    def __init__(self, count, coverage):
        super().__init__(f'Proposal has {count} operations+observations; case maximum is 40. '
                         'Preserve every approved condition, remove redundant operations, or report unsupported.')
        self.procedure_counts = [{'source_step': row['source_step'], 'count': len(row['step_indices'])}
                                 for row in coverage]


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
        if (not isinstance(block,dict) or set(block)!={'source_step','rationale','steps'}
                or type(block['source_step']) is not int or block['source_step']!=index
                or not isinstance(block['rationale'],str) or not block['rationale'].strip()
                or not isinstance(block['steps'],list) or not block['steps']
                or not isinstance(block['steps'][-1],dict) or block['steps'][-1].get('op') not in ('expect','http')):
            raise ValueError('Each ordered procedure needs actual observations and a rationale')
        start=len(steps)+1
        steps.extend(complete_step(step) for step in block['steps'])
        coverage.append({'source_step':index,'step_indices':list(range(start,len(steps)+1)), 'rationale':block['rationale']})
    case={'id':identifier,'steps':steps,'coverage':coverage}
    if 'access' in proposal:case['access']=proposal['access']
    if len(steps)>40:
        raise OversizedProposal(len(steps),coverage)
    compiled = browser_plan.case_dict(case)
    validate_control_lookups(compiled['steps'])
    return compiled
