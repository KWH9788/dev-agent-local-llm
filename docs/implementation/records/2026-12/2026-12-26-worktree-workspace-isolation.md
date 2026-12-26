# 구현 작업 기록 — 워크트리 작업 공간 및 머지 충돌 방지 경계 분리

## 적용 결정

- **PURPOSE-001, DEV-001**: 도메인 엔진(`requirements`, `development`, `qa`, `platform`)별 병렬 작업에서도 단일 사용자 개발·검증 흐름이 충돌 없이 동작하도록 작업 공간 루트와 저장소 내부의 역할을 분리한다.
- **CORE-001~007**: 제품의 승인·증거·모델 정책·수정 제한 규칙을 변경하지 않고 팀 Git 워크트리 운영과 호스트 런타임 경로 경계만 분리한다.

## 변경 내용

1. **워크트리 작업 공간 초기화 스크립트 추가 (`scripts/init-worktree-workspace.ps1`)**:
   - 저장소 밖 형제 디렉터리(`WorkspaceRoot`)에 `worktrees/{requirements,development,qa,platform}`(각각 `origin/main` detach)과 `runtime/{env,logs,pr-bodies,workspace/...}` 및 운영 `README.md`를 멱등하게 생성한다.
   - 저장소 내부 또는 저장소를 감싸는 경로는 중첩 충돌 방지를 위해 거부한다.
2. **워크트리 안전 팀 Git 스크립트 보완 (`scripts/team-workflow.ps1`)**:
   - `-Action Start`에 선택적 `-WorktreeRoot`를 추가해 저장소 밖 격리 워크트리에서 `codex/<작업명>` 브랜치를 시작할 수 있게 하고, 저장소 내부 경로는 거부한다.
   - `-Action Complete`가 연결된 워크트리(`git-dir != git-common-dir`)에서 실행될 때 다른 워크트리가 점유한 `main` 체크아웃과 충돌하지 않도록 원격·로컬 병합 검증 후 `origin/main`으로 detach하고 병합 브랜치를 삭제한다.
3. **외부 런타임 경로 선택 분리 (`scripts/runtime/development-session.py`, `config/compose/compose.yaml`, `.env.example`)**:
   - `DEV_AGENT_WORKSPACE_ROOT`와 `OFFICIAL_DOCS_DIR` 환경 변수로 잠금 파일·작업자 디렉터리·공식 문서 마운트를 저장소 밖 `runtime/workspace/`로 지정할 수 있게 했다(미지정 시 기존 저장소 내부 `workspace/` 유지).
4. **운영 문서 및 자동 테스트 보강**:
   - [워크트리 작업 공간 운영](../../../operations/worktree-workspace.md)에 역할별 소유 경로(머지 충돌 방지 경계)와 병렬 Docker 격리 규칙을 정리하고 `spark-github.md`, `repository-map.md`에 연결했다.
   - `scripts/test-team-workflow.ps1`에 중첩 경로 거부, 연결 워크트리 `Complete`, `init-worktree-workspace.ps1` 멱등성·경계 검사를 추가했고 `tests/e2e/session/development_session.py`에 `DEV_AGENT_WORKSPACE_ROOT` 격리 검증을 추가했다.

일반성 검토(`docs/agent-guidelines/generalizable-improvements.md`): 평가 로직이나 프롬프트 변경 없는 개발·Git 워크트리 격리 개선이며, 경로 경계 검사는 모든 저장소·역할 이름에 일반 적용된다.

## 검증 결과

- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test-team-workflow.ps1`: `PASS: all workflow tests` (기존 검사 + 중첩 경로 거부·연결 워크트리 `Complete`·`init-worktree-workspace.ps1` 멱등성 모두 통과, exit 0)
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-decisions.ps1`: `PASS: decision documentation structure. Runtime compliance is not checked.` (exit 0)
- `git diff --check`: 공백·줄바꿈 오류 0건 (exit 0)
- `python -m py_compile scripts/runtime/development-session.py tests/e2e/session/development_session.py`: 구문 오류 0건 (exit 0)
- **미실행(PR DGX CI 검증 대상)**: `tests/e2e/session/development_session.py` 실제 Linux 컨테이너 실행 및 `foundation-runtime`·`interview-runtime`·`decision-structure`·`main-protection`·`whitespace`·`required-checks`는 PR의 DGX CI에서 확인한다.

## 미완료 및 열린 질문

- 8080 운영 배포는 본 작업 범위 밖이다.
- 병합 완료 후 로컬 `C:/Users/김우현/Documents/ChatGPT/dev-agent-workspace`에 실제 워크트리 작업 공간을 생성하고 기준 커밋 동기화를 확인한다.
