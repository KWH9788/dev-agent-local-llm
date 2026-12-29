# 워크트리 작업 공간과 머지 충돌 방지 운영

병렬 작업이나 에이전트 협업 시 **작업 공간 루트(호스트 런타임·워크트리 관리)**와 **저장소 내부(도메인 엔진별 소스 코드)**의 역할을 물리적으로 분리해 브랜치 전환·머지 경로 충돌을 방지한다.

## 1. 작업 공간 루트와 저장소 내부의 역할 분리

| 영역 | 위치 | 역할 | Git 추적 |
| --- | --- | --- | --- |
| 기본 클론 (`main`) | `<상위폴더>/dev-agent-local-llm` | `origin/main` 기준선 확인·동기화 전용. 직접 편집 금지 | 추적 |
| 작업 공간 루트 | `<상위폴더>/dev-agent-workspace/` | 역할별 워크트리와 호스트 런타임 자산 관리 | 비추적 |
| 역할별 워크트리 | `<작업공간>/worktrees/<역할>/` | 도메인 엔진별 작업 브랜치(`codex/<역할>-<작업명>`) 전용 체크아웃 | 추적 |
| 외부 런타임 영역 | `<작업공간>/runtime/` | `.env`, PR 임시 본문(`pr-bodies/`), 로그(`logs/`), 작업자 잠금·공식 문서 캐시(`workspace/`) | 비추적 |

- 작업 공간 루트는 반드시 저장소 밖의 형제 디렉터리로 둔다. 저장소 안쪽이나 저장소를 감싸는 경로는 `scripts/init-worktree-workspace.ps1`과 `scripts/team-workflow.ps1 -Action Start -WorktreeRoot`가 거부한다.
- 런타임 잠금 파일과 공식 문서 마운트를 저장소 밖으로 분리하려면 `.env`에 `DEV_AGENT_WORKSPACE_ROOT`와 `OFFICIAL_DOCS_DIR`를 지정한다. 저장소 내부 `workspace/` 폴더는 Git에서 제거했으며, `OFFICIAL_DOCS_DIR` 미지정 시 Docker named volume(`official_docs`)이 마운트된다. `DEV_AGENT_WORKSPACE_ROOT` 미지정 시에만 개발 세션이 비추적 `workspace/` 폴백을 임시 생성한다.

## 2. 역할별 소유 경로(머지 충돌 방지 경계)

한 PR에서 여러 역할의 파일을 동시에 수정하면 병합 충돌이 커진다. 각 워크트리는 아래 담당 경로만 수정하고, 공용 진입점 연결이 필요하면 `platform` 통합 PR로 분리한다.

| 워크트리 역할 | 주 편집 소유 경로 | 공용 파일 원칙 |
| --- | --- | --- |
| `requirements` | `src/backend/dev_agent/engines/requirements/`, `src/frontend/src/engines/requirements/`, `tests/backend/unit/requirements/` | `main.py`·`main.jsx`·`config/` 직접 수정 지양 |
| `development` | `src/backend/dev_agent/engines/development/`, `src/frontend/src/engines/development/`, `tests/backend/unit/development/` | `main.py`·`main.jsx`·`config/` 직접 수정 지양 |
| `qa` | `src/backend/dev_agent/engines/qa/`, `src/frontend/src/engines/qa/`, `tests/backend/unit/qa/`, `tests/e2e/`, `tests/runtime/` | `main.py`·`main.jsx`·`config/` 직접 수정 지양 |
| `platform` | `src/backend/dev_agent/platform/`, `src/frontend/src/platform/`, `src/backend/dev_agent/main.py`, `src/frontend/src/main.jsx`, `config/`, `scripts/`, `AGENTS.md`, `docs/` | 공용 라우터·CI·환경 설정·전역 문서 통합 전담 |

## 3. 워크트리 작업 공간 초기화와 사용 명령

```powershell
# 1) 저장소 밖 형제 디렉터리에 역할별 워크트리 공간 생성 (멱등)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/init-worktree-workspace.ps1 `
  -WorkspaceRoot "C:\Users\<사용자>\Documents\ChatGPT\dev-agent-workspace"

# 2) 해당 역할 워크트리로 이동해 새 작업 브랜치 시작
Set-Location "C:\Users\<사용자>\Documents\ChatGPT\dev-agent-workspace\worktrees\qa"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/team-workflow.ps1 -Action Start -Name qa-my-task

# (또는 단발성 작업용 새 워크트리를 한 번에 생성)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/team-workflow.ps1 `
  -Action Start -Name qa-my-task `
  -WorktreeRoot "C:\Users\<사용자>\Documents\ChatGPT\dev-agent-workspace\worktrees"

# 3) PR 본문은 저장소 밖 runtime/pr-bodies/에 저장해 게시
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/team-workflow.ps1 `
  -Action Publish -Title "fix: 작업 제목" `
  -BodyFile "C:\Users\<사용자>\Documents\ChatGPT\dev-agent-workspace\runtime\pr-bodies\qa-my-task.md"

# 4) PR 병합 확인 후 같은 워크트리에서 정리 (main 점유 충돌 없이 origin/main detach 후 병합 브랜치 삭제)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/team-workflow.ps1 -Action Complete -PullRequest 123
```

## 4. 병렬 Docker 실행 격리

같은 호스트에서 두 개 이상의 워크트리를 동시에 실행할 때는 `runtime/env/<역할>.env`에 아래 값을 서로 다르게 지정해 컨테이너·네트워크·볼륨·포트 충돌을 막는다.

- `COMPOSE_PROJECT_NAME=dev-agent-<역할>`
- `HTTP_PORT` (예: 18180, 18280, 18380) 및 `PREVIEW_PORT` (예: 18189, 18289, 18389)
- `DEV_AGENT_WORKSPACE_ROOT=<작업공간>/runtime/workspace/<역할>`
- `OFFICIAL_DOCS_DIR=<작업공간>/runtime/workspace/official-docs`
