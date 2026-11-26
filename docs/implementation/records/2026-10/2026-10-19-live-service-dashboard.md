# 실제 조회 기반 서비스 상황판

## 적용 결정

- CORE-005: 지정 문서 모델의 허용 로컬 경로만 health/목록 조회하며 외부 AI 대체·고객 데이터 전송을 추가하지 않는다.
- CORE-003·006: 모델 API 도달 여부와 실제 추론·검증 성공을 구분한다. 완료·납품 판정 기능을 구현했다는 의미는 아니다.
- CORE-001·002·004·007: 문서 인계·승인·자동 수정은 이번 상황판 범위에 없다.

## 변경 내용

`/api/status`와 `/status` 화면으로 API 가동 시간·실제 DB 조회·문서 모델 API·현재 DB의 대화 상태 집계를 표시한다.
미설정·모델 불일치·부분 장애·조회 실패를 구분하며 이전 정상 상태나 0개를 미확인 값으로 대신 사용하지 않는다.
모델 상태 조회는 텍스트 생성 없이 health와 지정 모델 목록만 확인한다. 기존 DB readiness는 유지한다.
초기 화면을 UI_HOME 빌드 설정으로 선택하여 8080은 상황판을 유지하고 기존 프로젝트 화면도 별도 경로로 보존한다.
GPU·검증·납품 등의 미구현 항목에 가짜 값은 추가하지 않는다. 다른 인스턴스 DB의 수치를 합산하지 않는다.

## 검증 결과

- 최초 8080 운영 clone은 ff62a14이며 API·DB 확인 외 모델 문구가 고정임을 실제 화면과 API로 확인했다.
- DGX ARM64 Docker 29.6.2, 별도 `/home/data/dashboard-validation-20261019`에서 검사했다.
- `UI_HOME=status HTTP_PORT=18086 COMPOSE_PROJECT_NAME=foundation-test-dashboard bash scripts/tests/test-foundation.sh`: health/상태 검사 6개 OK, nginx 경유 상태 API 정상·실제 DB 중지 시 부분 장애·DB 복구·저장 보존 통과, 종료 코드 0. 증거 `/tmp/dashboard-foundation-20261019.log`.
- `HTTP_PORT=18085 COMPOSE_PROJECT_NAME=interview-test-dashboard bash scripts/tests/test-interview.sh`: 15개 검사 OK, 모형 모델 health/지정 모델/리디렉션/실패·미설정 구분 및 기존 인터뷰·삭제·재생성 검사 통과, 종료 코드 0. 증거 `/tmp/dashboard-interview-20261019.log`.
- 프런트엔드 Docker 빌드에서 Node 요청 ID 회귀 검사 1개 pass/0 fail 및 Vite 빌드 통과. UI_HOME=status 화면 빌드를 별도 UI 프로젝트에서도 확인했다.
- 18087의 별도 브라우저 테스트 인스턴스에서 실제 DGX 문서 모델 API·지정 모델 확인, 실제 빈 DB의 0개 집계, 프로세스 시간 표시를 확인했다. 텍스트 생성은 호출하지 않았다.
- 해당 테스트 DB만 중지해 API·모델 결과를 유지하면서 DB 실패·집계 — 표시를 확인했다. 테스트 API 중지 시 현재 상태 확인 불가·이전 숫자/시각 대신 — 표시를 확인했고 두 서비스를 복구했다. 운영 8080과 18083 인터뷰 서비스는 이 장애 검사에서 중지하지 않았다.
- 문서 구조와 git diff --check를 실행했다. 추가 상태 검사는 기존 foundation-runtime·interview-runtime 필수 CI와 최종 gate에서 실행된다.
- 8080 배포는 PR 병합 후 운영 clone 상태를 확인하고 DB·환경을 비공개 백업한 뒤 적용하도록 준비했다. 실제 CI·병합·운영 반영 결과는 PR과 최종 보고에서 확인한다.

## 미완료 및 열린 질문

GPU·개별 DGX 장비 관측, 실제 추론 품질·장기 운영은 이 화면에서 판정하지 않는다.
프로젝트·대화 집계는 접속한 인스턴스의 DB 기준이다. 인증·사용자별 접근 제어는 후속 범위다.
