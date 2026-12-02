# 트랙 A 5일차 공개 API 미리보기 통신

## 적용 결정

EVAL-001과 CORE-003·004·005·006을 적용한다. 공식 API 응답과 모형 실패에 실행 증거를 남기고 현재 승인본의 생성 결과에만 미리보기 권한을 연결한다.

## 변경 내용

격리된 앱에는 네트워크가 없다. 브라우저의 미리보기 게이트웨이에 공급자별 읽기 전용 요청을 추가한다. 신뢰하는 실행 환경이 목적지와 전송 항목을 고정하고 운영자가 지정한 현재 생성 버전에만 이 경로를 연다. 지표·국가·연도는 요청 입력이고 특정 실기 과제 이름이나 기대값은 사용하지 않는다. 사용자는 업무 기준을 승인하며 개발자가 기술 설정·검사를 담당한다.

사전 판별 기준은 동일 경로의 정상 데이터·빈 결과·시간 초과·잘못된 JSON, 임의 목적지 및 비활성 미리보기 차단, 다른 지표의 요청 처리다. 배포와 5일차 통합 판정은 별도 실행 증거를 요구한다.

## 검증 결과

공식 API v2에서 실제 GET의 HTTP 200, JSON, `Access-Control-Allow-Origin: *`를 확인했다. 공개 API 사용에는 인증 키가 필요하지 않으며 데이터 이용 조건에 출처 표시가 포함된다. [API 문서](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api) [요청 규격](https://datahelpdesk.worldbank.org/knowledgebase/articles/898581-api-basic-call-structures) [이용 조건](https://data.worldbank.org/summary-terms-of-use)

새 어댑터를 Docker에서 직접 실행해 캐나다 2019년 인구 관측값의 HTTP 200과 종료 0을 확인했다. 네트워크 없는 Docker에서 어댑터와 Chromium 미리보기 테스트 3개가 통과했다. 별도 지표의 모형 응답이 실제 미리보기 HTTP를 통해 DOM에 표시됐고, 다른 생성본·외부 Host·허용 외 메서드·중복이나 추가 쿼리·리디렉션을 거부했다. 빈 결과, 잘못된 JSON, 너무 큰 본문, 조회 대상 불일치와 시간 초과의 응답을 확인했다. `scripts/tests/test-interview.sh`의 필수 검사에 연결했다.

## 미완료 및 열린 질문

5일차 생성 모델의 공식 문서 수신, 실제 생성 앱의 브라우저 검사와 응답 순서 검사가 남아 있다.
