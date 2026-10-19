# 서비스 상황판 운영

## 화면과 설정

`/status`는 서비스 상황판, `/projects`는 프로젝트 선택 화면이다.
루트 `/`는 기본적으로 프로젝트 선택을 연다. 상황판을 첫 화면으로 사용할 때 `.env`에 `UI_HOME=status`를 지정하고 프런트엔드를 다시 빌드한다.
기존 프로젝트 화면은 `UI_HOME=projects`이며 공통 설정에 포트별 분기를 하드코딩하지 않는다.

## 실제 확인하는 항목

- API: `/api/status`의 응답 성공, 프로세스 시작 시각, monotonic 기준 프로세스 가동 시간. 호스트 가동 시간이 아니다.
- DB: 실제 프로젝트·대화 테이블 SELECT 성공. 연결 실패·테이블 조회 실패 시 확인 불가로 표시한다.
- 문서 모델: 허용한 로컬 주소의 `/health`와 `/v1/models`를 조회해 Qwen/Qwen3.6-35B-A3B가 있는지 확인한다.
  각 HTTP 요청의 연결/읽기 timeout은 2초이며 프록시·리디렉션·외부 대체는 사용하지 않는다. 텍스트 생성 요청과 고객 데이터 전송은 하지 않는다.
- 집계: 현재 인스턴스 DB의 프로젝트·전체 질문·pending/completed/failed 기록 수와 최근 completed 시각.
  pending은 응답 저장 대기 기록이며 실제 실행 중인 작업 수를 보장하지 않는다. 실패 수는 누적 이력이다.

브라우저는 조회 완료 후 10초 뒤 다시 조회한다. API 조회가 실패하면 이전 정상 상태·숫자를 현재 값처럼 유지하지 않는다.
DB 장애 시 API·모델 결과는 표시하고 DB 집계는 null/—로 표시한다. 조회 실패를 0개로 바꾸지 않는다.
모델은 미설정·설정 오류·API 응답 실패·지정 모델 불일치를 구분한다. API 연결 성공을 실제 추론 성공으로 표시하지 않는다.
`/api/health/ready`의 DB 기반 readiness 및 컨테이너 healthcheck 의미는 유지한다. `/api/status`는 부분 장애 정보도 전달하므로 API가 살아 있으면 HTTP 200이다.

문서 승인·앱 생성·검증·납품은 미구현으로 표시한다. GPU·두 DGX 장비 각각의 상태, 모델 품질, 장기 운영, 재부팅 복구는 이 화면의 측정 범위가 아니다.
서비스를 인스턴스별로 실행하면 DB도 분리된다. 8080 상황판의 수치는 18083 테스트 앱 DB를 합산하지 않는다.

## 검사와 배포

`bash scripts/test-foundation.sh`는 정상 집계와 실제 테스트 DB 중지 시 부분 장애 응답을 검사한다.
`bash scripts/test-interview.sh`는 모델 health/목록 모형 서버 검사와 기존 인터뷰 회귀를 함께 실행한다.
두 검사 모두 Docker에서 실행하며 기존 CI 필수 검사와 최종 gate에 연결되어 있다.

실제 서비스 배포는 병합 후 운영 clone의 깨끗한 상태를 확인하고 `git pull --ff-only origin main`을 실행한다.
`.env`와 DB를 비공개 경로에 백업하고, 모델 연결 설정과 `UI_HOME=status`를 지정한 뒤
`docker compose --env-file .env -f infra/compose/compose.yaml up -d --build --wait --wait-timeout 180`으로 적용한다.
`--volumes`로 운영 DB를 제거하지 않는다. 확인한 실제 주소·시각·결과는 해당 구현 기록에 남긴다.
