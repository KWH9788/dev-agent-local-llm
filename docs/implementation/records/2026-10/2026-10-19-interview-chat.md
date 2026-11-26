# 모델 연결·대화 저장·인터뷰 화면

## 적용 결정

- CORE-005: 지정 문서 모델을 허용한 사설 IP로만 호출한다. 프록시·리디렉션·외부 AI 대체를 하지 않는다.
- CORE-001·002·004·006: 후속 요구사항 문서·버전·승인·검증을 위한 인터뷰만 구현한다. 이 결정들의 전체 준수를 주장하지 않는다.
- CORE-003·007: 코드 검증·자동 수정은 이번 범위에 없다.

## 변경 내용

문서 모델 호출, PostgreSQL 단일 프로젝트·대화 저장, React 인터뷰 화면을 연결했다.
요청 ID로 중복 전송을 막고 DB 세션 잠금으로 한 요청씩 처리한다.
pending을 먼저 저장하며 서버 중단·모델 실패를 성공으로 표시하지 않는다.
다음 문맥에는 완료된 대화만 포함하며 실패 입력은 보존한다.
작성 중 내용과 미확인 요청 ID는 브라우저 localStorage에 보관한다.
기존 DB health와 모델 연결 설정 표시는 분리한다. nginx 응답 대기를 조정했다.
처음 도입한 스키마는 시작 시 멱등 생성하며 별도 ORM·마이그레이션 의존성은 추가하지 않는다.
운영·한도·API는 docs/operations/interview.md를 따른다.

## 검증 결과

- DGX ARM64, Docker 29.6.2의 별도 폴더 `/home/data/interview-chat-validation-20261019`에서 실행했다. 기존 운영 서비스·DB는 변경하지 않았다.
- `bash scripts/tests/test-interview.sh`: 모형 HTTP 모델·실제 PostgreSQL·nginx 검사 및 재생성 후 저장 보존 통과, 종료 코드 0. 최초 증거 `/tmp/interview-chat-test-20261019.log`.
- 최종 `TEST_LIVE_MODEL=1 DOCUMENT_MODEL_URL=http://100.120.80.79:8000/v1 DOCUMENT_MODEL_ALLOWED_IP=100.120.80.79 bash scripts/tests/test-interview.sh`: 9개 테스트 OK, 실제 DGX 응답 completed, 중복 요청·빈 입력 거부·재생성 보존 통과, 종료 코드 0. 증거 `/tmp/interview-chat-final-20261019.log`.
- 최종 `HTTP_PORT=18084 COMPOSE_PROJECT_NAME=foundation-test-interview bash scripts/tests/test-foundation.sh`: health 테스트 4개 OK, 실제 DB 장애 503/liveness 200·복구·저장 보존·관찰 성공/실패 판정 통과, 종료 코드 0. 증거 `/tmp/interview-foundation-final-20261019.log`.
- Windows 내장 브라우저와 전용 SSH 터널에서 실제 질문·모델 답변 표시, 새로고침 후 대화와 작성 중 입력 복원, 모델 설정 제거 시 실패 표시·질문 보존·다시 입력 버튼을 확인했다. 모델은 미정인 사용자 역할·권한을 질문했다. 단일 사례이며 인터뷰 품질 전체의 증거는 아니다.
- 프런트엔드 `npm ci`·`npm run build`는 위 Docker 검사에서 실행됐다.
- `check-decisions.ps1`, `git diff --check` 종료 코드 0. `test-team-workflow.ps1`은 샌드박스 Git 쓰기 제한으로 실패한 뒤, 승인된 Git 권한으로 재실행하여 종료 코드 0 및 모든 워크플로 검사 통과를 확인했다.
- CI에 interview-runtime과 최종 gate 의존성을 추가했다. GitHub 보호 규칙의 기존 네 검사를 유지한 채 interview-runtime 추가를 API로 확인했다. 실제 PR 검사·병합 결과는 PR에서 별도 확인한다.

## 미완료 및 열린 질문

문서 작성·버전별 승인·코드/임베딩 모델·앱 생성은 후속 범위다.
프롬프트는 미정 사항을 질문하도록 안내하지만 내용의 정확성을 기계적으로 보장하지 않는다.
네트워크 수준 외부 통신 차단·인증·장기 운영·일반적인 1분 응답은 이번 검증 범위 밖이다.
