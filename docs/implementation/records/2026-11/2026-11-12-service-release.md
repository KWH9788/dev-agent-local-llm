# 8080 운영 갱신과 배포 추적

## 적용 결정

CORE-001·002: 배포 커밋과 실행 중인 화면·API 버전을 연결한다. CORE-003: 실제 운영 주소의 실행 증거로 갱신을 판정한다. CORE-004·006: 기존 요구사항·승인·데이터와 제품의 운영자 납품 승인을 유지한다. CORE-005: 모델 전환 없이 기존 지정 DGX 문서 모델을 유지한다. CORE-007: 제품 수정 횟수·실행 이력을 초기화하지 않는다.

## 변경 내용

- 운영 clone은 main `2acb255`(PR #13)였으며 API 프로세스는 2026-10-28 시작 상태였다. 원격 main은 `f8d27cb`까지 진행됐지만 운영 재빌드가 없었다. 운영 `.env`는 `UI_HOME=status`이며 상황판에는 앱 생성·검증이 미구현이라는 오래된 문구도 있었다.
- 화면·API 이미지에 같은 `APP_REVISION`을 주입하고 `/api/status`·`/revision.txt`와 상황판에 버전을 표시한다. 정적 진입 문서·버전 파일에 no-store를 적용하고 현재 지원 기능 안내를 고친다.
- `scripts/runtime/deploy-service.sh`는 CI 확인 후 승인된 운영 갱신에 사용하는 명령이다. 깨끗한 main·대상 SHA·작업 중 여부를 확인하고 `.env`, DB dump, 이전 이미지와 기존 자료의 행 수·내용 해시를 보존한다. DB 컨테이너를 유지하며 앱만 재빌드하고 양쪽 버전·DB 상태·기존 자료를 비교한다. 초기 운영 DB에 생성/검증 테이블이 없는 경우에도 기존 테이블만 보존 비교한다.
- Git/운영 문서와 AGENTS.md의 완료 보고에 PR 병합과 8080 반영을 구분한다. 배포가 요청된 경우 실제 운영 사이트까지 확인한다. 새 평가 계획은 사용자의 업무 명세 승인과 시스템의 자동 검사 설계 책임을 명확히 한다.

## 검증 결과

- 승인된 DGX 전용 임시 폴더 `/tmp/dev-agent-day5.mhMqz5Qc`에서 `COMPOSE_PROJECT_NAME=foundation-test-release HTTP_PORT=18316 bash scripts/tests/test-foundation.sh` 종료 0. 비기본 커밋값의 화면/API 일치·revision.txt no-store·DB 장애/복구·재생성 저장을 확인했다. `release-foundation.log`, `release-foundation.exit`에 결과가 있다.
- 같은 위치의 `COMPOSE_PROJECT_NAME=interview-test-release HTTP_PORT=18317 bash scripts/tests/test-interview.sh` 종료 0. 기존 백엔드 69개와 Python/Node 격리 실행·독립 검증·수정·재생성 흐름을 확인했다. `release-interview.log`, `release-interview.exit`에 남겼다. 운영 DB에는 이 검사를 실행하지 않았다.
- 배포 스크립트 shell 문법 검사 종료 0, 잘못된 대상 SHA 호출은 종료 2로 거부했다. 동일 검사를 foundation CI에 연결했다. 문서 구조·링크·공백 검사를 실행한다.
- 배포 전 운영 자료는 프로젝트 3개·대화 3개·요구사항 0개·승인 0개였고 생성 테이블은 없었다. 덤프의 실제 복원 검증과 배포 후 기존 데이터 동일성 확인은 구분한다.
- 로컬 CUA 브라우저는 Work 설정에서 비활성화돼 실패했다. 사용자가 DGX Docker 브라우저로 읽기 전용 화면 확인을 별도 승인했다. 고정 Playwright 1.56.0 이미지·패키지를 준비하며 [공식 Docker 안내](https://playwright.dev/python/docs/docker)의 이미지/패키지 버전 일치 원칙을 따른다.
- PR #24의 필수 CI 6개 성공·main 병합 후 2026-11-12 00:30 KST에 운영을 `f6d19542bb98e33fcc2111a75611cc63b638daf9`로 실제 갱신했다. `deploy-service.sh` 종료 0. 실제 PC에서 `http://100.120.80.79:8080/revision.txt`와 `/api/status`의 SHA 일치, API·DB 정상과 문서 모델 available을 확인했다.
- 비공개 증거는 DGX `/home/data/dev-agent-deployments/2026-11-12-8080-release`에 있다. `.env`·12KiB custom DB dump·목차·해시·이전 이미지 ID·빌드/시작 로그를 보관했다. 기존 4개 테이블의 행 수·내용 해시는 전후 동일하다. DB 컨테이너 ID는 유지됐고 시작 시각도 2026-10-14 그대로였다. dump 실제 복원 시험은 수행하지 않았다.
- 승인된 Docker 브라우저로 실제 서비스 네트워크의 `/status`→`/projects`→기존 프로젝트를 읽기 전용으로 확인했다. 운영 프로젝트 3개·요구사항 UI·화면/API 전체 SHA 일치, page/console 오류 0·쓰기 요청 0. `browser/browser-result.json`, `status.png`, `projects.png`, `existing-project.png`에 증거가 있다. 사전 검사에서 컨테이너 UID 차이로 캡처 쓰기가 실패했고, 증거 폴더 소유자의 비관리자 UID로 맞춘 뒤 통과했다. 권한 확대나 운영 자료 쓰기는 없었다.
- 실제 화면의 긴 SHA가 상태 카드 밖으로 넘치는 것을 시각 확인해 `overflow-wrap:anywhere`를 추가한다. 후속 Docker 빌드와 40자리 SHA를 사용한 별도 브라우저 검사가 종료 0이다. 카드의 scrollWidth/clientWidth도 비교해 넘침이 없음을 확인했다. 운영 재반영은 초기 배포 증거와 구분하며, 최종 실행 중인 SHA는 `/api/status`·`/revision.txt`와 새 배포 증거에서 확인한다.

## 미완료 및 열린 질문

- 최초 운영 갱신과 읽기 전용 화면 확인은 완료했다. 이후 제품 코드 변경도 배포 여부를 별도로 확인한다. 과거 배포 성공으로 새 코드 반영을 주장하지 않으며 배포 실패 시 DB 자동 초기화·복원으로 숨기지 않는다.
- 코드 모델은 기존 운영 환경에서 상주하지 않았다. 최신 앱 배포가 코드 모델 추론 준비를 뜻하지 않는다. 이번 작업은 문서 모델 중단·코드 모델 전환을 하지 않는다.
- 게임/사이트의 명세→자동 검사 설계 평가 계획은 후속 구현이며 게임 지원 완료를 뜻하지 않는다.
