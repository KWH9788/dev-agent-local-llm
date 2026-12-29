# 구현 작업 기록

## 적용 결정

- **CORE-001~007, DEV-001**: 제품 핵심 원칙·승인 경계·격리 실행·로컬 추론 정책은 변경하지 않고, 평면 나열되어 있던 호스트 런타임·운영 배포 스크립트를 역할별 폴더로 정리해 유지보수성과 경로 소유 경계를 명확히 했다.
- **TEAM-001~005**: `scripts/*.ps1` 기존 진입 경로(`check-decisions.ps1`, `team-workflow.ps1`, `test-team-workflow.ps1`, `init-worktree-workspace.ps1`)는 저장소 작업 지침 호환성을 위해 유지했다.

## 변경 내용

### 일반성 검토 (`docs/agent-guidelines/generalizable-improvements.md`)

1. **일반적인 실패 원인**: `scripts/runtime/` 단일 폴더에 개발 세션, 실행기, 검증(레거시·차세대 QA), 미리보기, 공통 브릿지, 운영 배포 스크립트 27개가 평면 혼재되어 있어 책임 경계와 의존 방향 파악이 어려웠다.
2. **공통 해결 원리와 범위**: `scripts/runtime/`의 27개 스크립트를 역할별 하위 폴더 6개와 `scripts/deploy/`로 분리하고, 모든 내부 상대 경로 깊이(`../../..`, `parents[3]`), 테스트·CI·운영 문서 참조 경로를 일괄 갱신했다. 특정 과제나 테스트에 맞춘 분기는 없다.
3. **책임과 정보 경계**: 실행·검증·미리보기의 컨테이너 격리 옵션, 읽기 전용 마운트, `PYTHONPATH` 범위(`scripts/runtime/qa-next`로 축소) 및 사용자 절차 경계를 유지했다.
4. **독립 판별 방법**: 구 경로 잔존 검색 0건, 모든 `.sh` LF 및 `bash -n` 구문 검사, 모든 `.py` 컴파일 및 `.mjs` 구문 검사, `check-decisions.ps1`, `test-team-workflow.ps1`, DGX PR CI 전체 3종(`policy-and-lint`, `runtime-checks`, `required-checks`) 통과로 검증한다.
5. **미검증 항목**: Windows PowerShell 5.1 CI(임시 DGX 모드), 실제 DGX GPU 모델 추론 및 8080 운영 서비스 배포는 이번 작업 범위에 포함되지 않아 미실행이다.

### 폴더 구조 재편 (27개 파일)

- `scripts/deploy/` (1): `deploy-service.sh`
- `scripts/runtime/session/` (2): `start-development.sh`, `development-session.py`
- `scripts/runtime/shared/` (2): `backend-command.sh`, `extract-generated.py`
- `scripts/runtime/execution/` (6): `execution-worker.sh`, `run-queued-generation.sh`, `run-generated.sh`, `check-generated.py`, `check-generated.mjs`, `check-browser-syntax.mjs`
- `scripts/runtime/verification/` (10): `verification-worker.sh`, `run-queued-verification.sh`, `run-verification.sh`, `verification-bundle.py`, `probe-verification.py`, `probe-browser.py`, `run-ui-interface.sh`, `probe-ui-interface.py`, `button_action.py`, `relay-button.py`
- `scripts/runtime/qa-next/` (2): `qa_next_worker.py`, `qa_sandbox.py`
- `scripts/runtime/preview/` (4): `preview-worker.sh`, `preview-worker.py`, `preview-request.py`, `world_bank_preview.py`

### 참조·CI·문서 갱신

- 테스트·러너: `tests/runners/lib/session.sh`, `tests/runners/test-foundation.sh`, `tests/runners/test-code-runner.sh`, `tests/runners/suites/qa-next.sh`, `tests/runners/suites/legacy-opt-in.sh`, `tests/e2e/session/development_session.py`, `tests/e2e/delivery/test_world_bank_preview.py`, `tests/e2e/verification/{browser_docker,bundle_docker,button_observer,test_public_data_browser}.py`
- CI 워크플로: `.github/workflows/pr-checks.yml`의 `bash -n` 구문 검사 대상을 `scripts/deploy/*.sh`, `scripts/models/*.sh`, `scripts/runtime/*/*.sh`까지 확대했다.
- 문서: `README.md`, `docs/architecture/repository-map.md`, `docs/operations/{code-generation,delivery,qa-next,spark-github,verification}.md`

## 검증 결과

- 구 경로 잔존 검색 (`git grep -n -E 'scripts/runtime/[^/]+\.(sh|py|mjs)'` 과거 기록 제외): 0건 (exit 1).
- 셸 줄바꿈(LF) 검증: `scripts/`, `tests/runners/` 전체 `.sh` 중 CRLF 0건.
- 셸 구문 검증 (`bash -n tests/runners/*.sh tests/runners/lib/*.sh tests/runners/suites/*.sh scripts/deploy/*.sh scripts/models/*.sh scripts/runtime/*/*.sh`): `BASH_SYNTAX_OK` (exit 0).
- Python 컴파일(`py_compile`) 및 Node 구문 검증(`node --check`): exit 0.
- `scripts/check-decisions.ps1`: PASS (exit 0).
- `scripts/test-team-workflow.ps1`: PASS (exit 0).
- `git diff --check`: exit 0.
- DGX PR CI (`policy-and-lint`, `runtime-checks`, `required-checks`): PR 발행 후 확인 예정.

## 미완료 및 열린 질문

- 8080 운영 서비스 배포는 요청 범위에 포함되지 않아 미반영이다.
- 향후 8080 운영 배포 시 `docs/operations/spark-github.md`의 갱신된 경로(`scripts/deploy/deploy-service.sh`)를 사용한다.
