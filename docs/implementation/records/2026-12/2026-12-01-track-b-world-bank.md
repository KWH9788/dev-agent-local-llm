# 세계은행 공식 지표 문서 독립 검색

## 적용 결정

CORE-001·002에 따라 인계할 문서에 출처와 확인 시점을 남긴다. EVAL-001에 따라 실제 HTTP 응답과 모형 검사를 구분한다. CORE-004·005의 승인본과 모델 설정을 변경하지 않는다.

## 변경 내용

일반 원인은 생성기에 외부 인터페이스의 근거를 전달할 경로가 없다는 점이다. 한 제공자의 v2 공식 한국어 지표 메타데이터와 실제 응답 예시를 수집하고, 요구 문장에서 공식 명칭을 찾아 같은 형식의 문서를 반환한다. 출처·파라미터·응답 구조를 제공하되 고객 소스나 평가 정답은 수집하지 않는다. 검색 입력은 앱 요구 문장 하나다. 사용자가 기술 검사를 작성할 필요가 없다.

사전 판별 기준은 서로 다른 지표 요청에서 올바른 문서가 반환되고 무관한 요청은 빈 배열이며, 갱신 실패가 기존 문서를 덮어쓰지 않는 것이다. 실제 응답의 지표 ID와 요청한 예시 국가·연도를 수집 시 대조한다.

## 검증 결과

- 최종 Docker 검사 `python -m unittest -v tests.unit.test_official_docs` 4개 통과(종료 0). 다른 분야의 모형 문서 검색·복수/빈 결과, 네트워크 없는 캐시 재사용, 잘못된 지표 거부, 갱신 실패 보존·재시도를 검사했다. 필수 인터뷰 CI의 단위 검사 목록에 연결했다.

- 2026-12-01 21:17 KST에 Docker Python 3.12에서 공식 메타데이터 2건과 2019년 캐나다 응답 예시 2건을 수집했다. 캐시의 실제 조회 시각은 `2026-12-01T12:17:25.050359+00:00`이다. 공식 [호출 구조](https://datahelpdesk.worldbank.org/knowledgebase/articles/898581-api-basic-call-structures)와 [API 소개](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api-documentation)를 대조했다. 인증 키 없이 성공했으며 메타데이터 GET 응답에서 `Access-Control-Allow-Origin: *`를 확인했다. 실제 브라우저 호출은 미실행이다.
- 기존 캐시를 읽기 전용으로 마운트하고 네트워크를 차단한 컨테이너에서 아래 결과를 얻었다. 값은 문서와 함께 전달되는 **호출 예시**다. 사용자 요구의 실제 국가·연도 데이터는 생성된 앱에서 별도로 조회한다.

|검색 입력|반환한 문서|응답 예시에서 확인한 값|
|---|---|---|
|국가별 인구를 비교하는 앱|SP.POP.TOTL|[CAN, 2019, 37618495](https://api.worldbank.org/v2/ko/country/CAN/indicator/SP.POP.TOTL?date=2019&source=2&format=json)|
|기대수명을 보여줘|SP.DYN.LE00.IN|[CAN, 2019, 82.1585365853659](https://api.worldbank.org/v2/ko/country/CAN/indicator/SP.DYN.LE00.IN?date=2019&source=2&format=json)|
|서울 현재 초미세먼지|빈 배열|예시 없음|

### A에 인계할 형식과 재실행

입력은 요구 문장 하나다. JSON 응답에는 `requirement`, `api_version`, `retrieved_at`, `documents`가 있다. 각 문서는 지표 ID·이름·설명, GET 주소와 필수 경로 변수, 질의 변수, 응답 구조와 예시 레코드, 공식 메타데이터·예시·호출 가이드·이용 조건 URL 및 제공자 정보를 포함한다. 미일치 시 같은 형식에서 `documents`는 빈 배열이다. 갱신 오류는 실패로 전달하며 기존 파일을 보존한다.

백엔드 컨테이너 안에서 쓰기 가능한 캐시 경로로 실행한다. 세션 간 보존하려면 해당 디렉터리를 볼륨으로 마운트한다.

```sh
python -m dev_agent.features.official_docs --cache /tmp/world-bank.json refresh
python -m dev_agent.features.official_docs --cache /tmp/world-bank.json search '국가별 인구를 비교하는 앱'
```

검색 시 캐시가 없거나 수집 후 7일이 지나면 두 지표를 함께 갱신한다. 검색이 없는 기간에는 외부 호출이 없다. 갱신 1회에 GET 4회를 순차 실행한다. 공식 문서에서 초당 호출 한도는 확인하지 못했다. [세계은행 이용 조건](https://data.worldbank.org/summary-terms-of-use)에 따라 원 제공자와 지표별 조건을 함께 확인한다.

## 미완료 및 열린 질문

트랙 A와 반환 형식 합의, 생성기 연결 및 같은 요청·같은 모델에서 검색 유무 비교는 별도 합류 단계다.
