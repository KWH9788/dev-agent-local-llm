# 프로젝트 선택·새 채팅·삭제

## 적용 결정

- CORE-005: 지정 문서 모델·사설 추론 경로를 유지하고 다른 프로젝트의 대화를 모델 문맥에 섞지 않는다.
- 인터뷰 결정의 한 번에 한 프로젝트 처리 원칙은 전역 DB 잠금으로 유지한다. 여러 프로젝트의 보관·선택과 동시에 여러 모델 요청을 처리하는 것은 구분한다.
- CORE-001·002·004·006: 프로젝트 ID가 있는 인터뷰 저장을 확장한다. 문서·승인·검증 증거의 전체 요구사항은 아직 후속 범위다.
- CORE-003·007의 코드 검증·자동 수정은 이번 범위에 없다.

## 변경 내용

접속 시 프로젝트 목록에서 기존 채팅 이어가기·새 프로젝트 생성·삭제를 선택한다.
프로젝트 이름·질문 수·최근 활동을 표시하고 새 프로젝트는 빈 채팅을 연다.
삭제 전 영구 삭제 범위를 안내하고 프로젝트 이름을 정확히 입력해야 한다. 서버도 이름을 확인하고 프로젝트·해당 대화를 원자적으로 삭제한다.
기존 id=1 제한을 제거하고 ID sequence를 추가하며 기존 대화와 ID는 유지한다. 삭제한 ID는 재사용하지 않고 빈 목록에 프로젝트를 자동 재생성하지 않는다.
조회·모델 문맥·입력 길이 집계·작성 중 draft/outbox는 프로젝트별로 분리한다. 다른 프로젝트의 요청 ID는 재사용할 수 없다.
기존 브라우저 draft/outbox는 프로젝트 1에서 이전하며 프로젝트 전환 시 이전 응답이 새 채팅을 덮어쓰지 않게 한다.
생성 요청도 UUID로 중복 방지한다. 모델 응답 중에는 생성·삭제·추가 추론을 전역 잠금으로 거부한다.
기존 CI interview-runtime에서 프로젝트 기능·기존 스키마 업그레이드 검사를 함께 실행한다.

## 검증 결과

- DGX ARM64, Docker 29.6.2, 별도 `/home/data/project-chat-validation-20261019`에서 실행했다.
- `COMPOSE_PROJECT_NAME=interview-test-projects HTTP_PORT=18085 bash scripts/tests/test-interview.sh`: PostgreSQL 테스트 13개 OK, 프로젝트 API·삭제·재생성 보존 검사 통과, 종료 코드 0. 증거 `/tmp/project-chat-test-20261019.log`.
- 최종 `TEST_LIVE_MODEL=1`과 지정 DGX 주소로 같은 검사를 실행했다. 13개 테스트 OK, 실제 모델 응답 completed, 삭제 후 404·다른 프로젝트 보존·재생성 보존 통과, 종료 코드 0. 증거 `/tmp/project-chat-final2-20261019.log`.
- `HTTP_PORT=18084 COMPOSE_PROJECT_NAME=foundation-test-projects bash scripts/tests/test-foundation.sh`: health 4개 OK, DB 장애·복구·저장 보존·관찰 판정 통과, 종료 코드 0. 증거 `/tmp/project-chat-foundation-20261019.log`.
- 실제 Tailscale HTTP 브라우저에서 crypto.randomUUID 미지원으로 생성 실패를 재현했다. crypto.getRandomValues UUID로 변경한 뒤 같은 주소에서 프로젝트 생성과 실제 메시지 전송 성공을 확인했다. Node 회귀 검사 1개 pass/0 fail 및 Vite 빌드 통과를 Docker에서 확인했다.
- 일반 자동 조회의 작성 잠금 경쟁과 조회 성공이 전송 오류를 지우는 동작을 수정했다. 최종 브라우저에서 B 요청 전송 후 A로 전환해 A의 입력이 보존되고 B의 응답이 섞이지 않음을 확인했다.
- 브라우저에서 기존 채팅 이어가기·새 프로젝트의 빈 채팅·목록 재접속·프로젝트별 draft 복원·삭제 이름 불일치 시 버튼 비활성/일치 시 활성·삭제 취소를 확인했다. 실제 삭제는 격리 DB 테스트와 HTTP API 검사에서 확인했다.
- 기존 테스트 화면을 갱신하기 전 pg_dump 백업을 만들고 전체 기존 대화의 JSON checksum 일치를 확인했다. 최초 원본 백업 `/home/data/project-chat-validation-20261019/before-project-selection-20261019T140725Z.sql`.
- 초기 갱신 확인 스크립트의 마지막 URL에 Windows CR 문자가 붙어 curl이 실패했다. 임시 스크립트를 LF로 고친 최종 갱신은 종료 코드 0, 웹·프로젝트 API HTTP 200과 checksum 보존을 확인했다. 증거 `/tmp/project-chat-preview-final2-20261019.log`.
- Windows PC에서 `http://100.120.80.79:18083/api/projects` HTTP 200을 확인했다. 브라우저 검사에서 만든 프로젝트 2·3만 제목·입력 내용 일치 확인 후 정리했으며 기존 프로젝트 1은 유지했다.
- 문서 구조·공백 검사를 실행했다. CI는 기존 interview-runtime에서 프로젝트 API 검사와 프런트엔드 회귀 검사를 실행한다. 실제 PR 필수 검사·병합 결과는 PR에서 확인한다.

## 미완료 및 열린 질문

사용자 계정·권한, 삭제 복구, 요구사항 문서·승인은 후속 범위다.
삭제는 되돌릴 수 없으며 신뢰하는 사설망의 초기 운영자 화면을 전제로 한다.
