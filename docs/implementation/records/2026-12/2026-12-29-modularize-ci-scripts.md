# 구현 작업 기록 — CI 러너 스크립트 응집도·결합도 개선 분리

## 적용 결정

- **TEAM-001~005, DEV-001**: 기존 진입 명령(`tests/runners/test-foundation.sh`, `tests/runners/test-interview.sh`)과 PR 필수 검사 3종(`policy-and-lint`, `runtime-checks`, `required-checks`)을 유지하면서 내부 스크립트의 응집도를 높이고 결합도를 낮춘다.
- **CORE-001~007**: 모든 기존 제품·승인·격리 실행·`qa_next`·미리보기·납품·재생성·5화면 검증 범위를 그대로 보존한다.

## 변경 내용

1. **공통 실행 프리미티브 분리 (`tests/runners/lib/`)**:
   - `lib/common.sh`: 저장소 루트 이동(`cd_repo_root`), Compose 래퍼(`compose`), 테스트 프로젝트 접두사 가드(`require_compose_project_prefix`), 빈 루프백 포트 배정(`free_port`, `allocate_distinct_port`), 단계 로그(`phase`), 고정 이미지 상수(`PYTHON_SLIM_IMAGE`, `BROWSER_IMAGE`)를 단일 출처로 통합해 `test-foundation.sh`와 `test-interview.sh` 간 중복을 제거했다.
   - `lib/session.sh`: 호스트 개발 세션 시작·종료(`start_dev_session`, `stop_dev_session`), 프로브 폴링(`wait_probe`), 백엔드 모형 포트 대기(`wait_backend_ports`)를 명시적 `$scratch` 디렉터리 계약(`session.pid`, `development.log`)으로 캡슐화해 파일 간 암묵적 전역 변수 공유를 제거했다.
2. **도메인별 응집 스위트 분리 (`tests/runners/suites/`)**:
   - `host-session.sh`: Compose 스택 없이 실행되는 호스트 세션·미리보기 대기 계약 검사.
   - `backend-unit.sh`: 22개 백엔드 단위 테스트를 4대 축(`requirements`, `development`, `qa`, `platform`) 순으로 명시 실행.
   - `qa-next.sh`: 기본 독립 QA(`NextBrowser`, `NextHurl`, 샌드박스·워커 테스트, `qa_next_test` DB 프로브).
   - `core-api-and-execution.sh <scratch> <mode>`: 인터뷰·요구사항·생성 HTTP 쓰기와 격리 실행 검증.
   - `verification-and-repair.sh <scratch>`: 코드 모형 서버(`19092` 포트 대기 포함), HTTP/브라우저 검증·수정, 미리보기·피드백·스토리지, 번들 계약, 납품 ZIP 검증.
   - `persistence-and-ui.sh <scratch> <mode>`: 작업자 종료·소켓 정리·컨테이너 재생성·저장 보존 확인·5화면 브라우저 흐름.
   - `legacy-opt-in.sh <stage> [scratch]`: 선택 실행 전용 구형 QA 시제품·공개데이터·64건 기준선을 기본 경로에서 완전히 분리.
3. **얇은 오케스트레이터와 문법 가드**:
   - `tests/runners/test-interview.sh`를 219줄 단일 스크립트에서 61줄 오케스트레이터(환경·포트·스택·`cleanup` 소유 + 스위트 순차 호출)로 축소했고, `test-foundation.sh`도 `lib/common.sh`를 재사용하도록 정리했다.
   - `.github/workflows/pr-checks.yml`의 `runtime-checks` 시작 단계에 `bash -n tests/runners/*.sh tests/runners/lib/*.sh tests/runners/suites/*.sh`를 추가해 opt-in 스위트 포함 모든 셸 스크립트의 문법 오류를 즉시 검출하도록 했다.

일반성 검토(`docs/agent-guidelines/generalizable-improvements.md`): 테스트 판정 로직이나 기대값 변경 없이 CI 스크립트의 모듈 경계와 중복 제거만 수행했다.

## 검증 결과

- 로컬 Windows 검증:
  - `scripts/check-decisions.ps1`: PASS (exit 0)
  - `scripts/test-team-workflow.ps1`: PASS (exit 0)
  - `git diff --check`: 오류 0건 (exit 0)
  - 모든 신규·수정 `.sh` 파일 LF 줄바꿈 검증 및 `bash -n` 문법 검사(Git Bash 존재 시 실행, 미설치 시 DGX CI에서 실행)
- DGX CI(`runtime-checks`, `policy-and-lint`, `required-checks`): PR 게시 후 전 스위트 실제 실행·통과 확인.

## 미완료 및 열린 질문

- 8080 운영 배포는 본 작업 범위 밖이다.
- 각 스위트를 독립된 별도 Compose 스택으로 병렬 실행하는 구조는 현재 단일 DGX 러너 자원 제한(CPU 2코어·메모리 6GiB)상 오히려 스택 중복 기동 비용이 커지므로 채택하지 않았다.
