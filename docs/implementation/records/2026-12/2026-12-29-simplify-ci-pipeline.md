# 구현 작업 기록 — CI 파이프라인 단순화 및 구형·중복 검사 분리

## 적용 결정

- **TEAM-001~005, DEV-001**: 2026-12-29 사용자 승인으로 PR 필수 검사를 6개에서 핵심 3개(`policy-and-lint`, `runtime-checks`, `required-checks`)로 단순화하고, 매 PR마다 브랜치 보호 API를 재조회하던 메타-CI와 구형 QA 반복 측정을 정리했다. `main` 직접 푸시 금지, 관리자 보호, squash 자동 병합, 최종 gate 원칙은 유지한다.
- **CORE-001~007**: 제품의 승인·증거·격리 실행·로컬 모델 정책·3회 수정 제한을 검사하는 핵심 단위·HTTP·`qa_next`·미리보기·납품·재생성·5화면·격리 실행기·모델 수명주기 테스트는 모두 기본 PR CI에 유지한다.

## 변경 내용

1. **GitHub Actions 6개 job → 핵심 3개 job 통합 (`.github/workflows/pr-checks.yml`, `.github/main-protection.json`)**:
   - `policy-and-lint`: 공백 검사(`git diff --check`), 결정 문서 구조 검사(`check-decisions.ps1`), 팀 워크플로 테스트(`test-team-workflow.ps1`)를 하나의 job으로 통합했다.
   - `runtime-checks`: `test-foundation.sh`, `test-preview-dns.sh`, `test-interview.sh`, `test-code-runner.sh`, `test-model-lifecycle.sh`를 순차 실행한다.
   - `required-checks`: 선행 2개 job(`policy-and-lint`, `runtime-checks`)의 실제 `success`만 허용하는 최종 gate다.
   - GitHub 서버가 자체 강제하는 브랜치 보호를 전용 App으로 매 PR 재조회하던 `main-protection` job과 `scripts/check-main-protection.ps1`, `scripts/wait-protection-check.ps1`, `team-workflow.ps1`의 10분 대기 루프를 제거했다.
2. **구형 QA 반복·과도기 이미지·보류 검사 분리 (`tests/runners/test-interview.sh`, `tests/runners/test-foundation.sh`)**:
   - PR #181로 `qa_next` 기본 전환이 완료된 뒤에도 10분 이상을 점유하던 구형 고정 계획 64건 기준선 및 2회 반복(`browser_docker.py`, `QA_REPEAT=1`, `live_button.py`, `test_qa_baseline.py`)은 `RUN_LEGACY_BROWSER_BASELINE=1` 선택 실행으로 분리했다(빠른 매니페스트·해시 계약 검사 `bundle_docker.py`는 기본 유지).
   - 과도기 시제품 이미지(`Hurl.Dockerfile`, `Browser.Dockerfile`)는 `RUN_LEGACY_QA_PROTOTYPES=1`로, 보류된 World Bank 공개데이터 브라우저 검사(`preview-public-api`)는 `RUN_PUBLIC_DATA_TESTS=1`로 분리했다.
   - `test-foundation.sh`와 `test-interview.sh`가 고정 포트(`18080`, `18082`, `18089`) 대신 빈 루프백 포트를 자동 배정하도록 변경해 중단된 실행과의 포트 충돌을 방지했다.
3. **테스트·문서 갱신 (`scripts/test-team-workflow.ps1`, `docs/operations/spark-github.md`, `docs/planning/team-github-decisions.md`)**:
   - 삭제된 보호 조회 스크립트 모의 테스트를 정리하고, 변경 근거와 이력을 문서에 기록했다.

일반성 검토(`docs/agent-guidelines/generalizable-improvements.md`): 제품 판정 기준이나 테스트 기대값을 약화하지 않고, 이미 대체·보류된 구형 기준선과 메타-CI 중복만 분리했으며, 동적 포트 할당으로 환경 충돌 재발을 근본 방지한다.

## 검증 결과

- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test-team-workflow.ps1`: `PASS: all workflow tests` (exit 0)
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-decisions.ps1`: `PASS: decision documentation structure. Runtime compliance is not checked.` (exit 0)
- `git diff --check`: 오류 0건 (exit 0)
- **실서버 보호 설정 및 DGX CI 검증(PR 게시 직후 실행)**: `.github/main-protection.json` 적용 후 API 재조회 및 DGX 러너의 `policy-and-lint`, `runtime-checks`, `required-checks` 3종 실제 통과·소요 시간 확인.

## 미완료 및 열린 질문

- 8080 운영 배포는 본 작업 범위 밖이다.
- 구형 QA 엔진(`engines/qa/verification/` 및 `config/qa/{Hurl,Browser}.Dockerfile`) 코드 자체의 최종 폐기 여부는 `qa_next` 안정화 이후 별도로 결정한다.
