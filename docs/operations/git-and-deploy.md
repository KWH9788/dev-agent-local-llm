# 팀 Git · 워크트리 · 8080 배포 운영

저장소: `https://github.com/KWH9788/dev-agent-local-llm` (`main` 보호, 리뷰 승인 0명, 필수 CI 3개 `policy-and-lint` · `runtime-checks` · `required-checks` 통과 후 squash 자동 병합).

## 1. 표준 작업 흐름 (`team-workflow.ps1`)

`main`에서 직접 편집하거나 강제 푸시하지 않는다. macOS·Linux에서는 `powershell`을 `pwsh`로 바꿔 실행한다.

```powershell
# 1) 최신 origin/main 기준 작업 브랜치 생성 (codex/<작업명>)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/team-workflow.ps1 -Action Start -Name feature-name

# 2) 검사 후 작업 파일만 명시적으로 stage (git add . 금지)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-decisions.ps1
git diff --check
git add -- path/to/file

# 3) 저장소 밖 UTF-8 PR 본문 파일로 커밋·푸시·PR·자동 병합 요청
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/team-workflow.ps1 `
  -Action Publish -Title "변경 목적" -BodyFile "$env:TEMP\task-pr.md"

# 4) 실제 MERGED 확인 후 브랜치 정리 (자동 병합 예약만으로 Complete 실행 금지)
gh pr checks <번호> --required
gh pr view <번호> --json state,mergeStateStatus,url
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/team-workflow.ps1 -Action Complete -PullRequest <번호>
```

- `main`이 앞서면 작업 브랜치에서 `git fetch origin main` → `git merge origin/main` 후 검사·Publish를 재실행한다.
- 보호 설정 원본은 [.github/main-protection.json](../../.github/main-protection.json)이며 변경 시 관리자 API로 적용·재조회한다.

## 2. 병렬 워크트리 작업 공간

같은 PC에서 병렬 작업할 때는 저장소 밖 형제 디렉터리에 역할별 워크트리를 두고 소유 경로 안에서만 편집한다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/init-worktree-workspace.ps1 `
  -WorkspaceRoot "C:\Users\<사용자>\Documents\ChatGPT\dev-agent-workspace"
```

| 워크트리 역할 | 주 편집 소유 경로 | 공용 파일 원칙 |
| --- | --- | --- |
| `requirements` | `src/*/engines/requirements/`, `tests/backend/unit/requirements/` | `main.py`·`main.jsx`·`config/` 직접 수정 지양 |
| `development` | `src/*/engines/development/`, `tests/backend/unit/development/` | `main.py`·`main.jsx`·`config/` 직접 수정 지양 |
| `qa` | `src/*/engines/qa/`, `tests/backend/unit/qa/`, `tests/e2e/`, `tests/runtime/` | `main.py`·`main.jsx`·`config/` 직접 수정 지양 |
| `platform` | `src/*/platform/`, `main.py`, `main.jsx`, `config/`, `scripts/`, `AGENTS.md`, `docs/` | 공용 진입점·CI·설정 통합 전담 |

## 3. Spark 8080 운영 반영

PR 병합과 8080 운영 배포는 별개다. 운영 반영 완료 보고는 실제 사이트(`/status`, `/revision.txt`, `/api/status`) 버전 일치와 기존 DB 보존 확인 후에만 작성한다.

```bash
cd /home/data/dev-agent-local-llm
git fetch origin main
release_sha=$(git rev-parse origin/main)
release_script=$(mktemp)
git show "$release_sha:scripts/deploy/deploy-service.sh" > "$release_script"
bash "$release_script" "$release_sha" /home/data/dev-agent-deployments/NEW_RELEASE_DIRECTORY
rm "$release_script"
```

- `NEW_RELEASE_DIRECTORY`는 매 배포마다 새 경로를 사용한다 (재사용 거부).
- 스크립트는 `.env`·DB dump·이전 이미지(`dev-agent-rollback-SERVICE:PREVIOUS_SHA`)를 보존하고 DB 컨테이너·볼륨을 삭제하지 않은 채 앱만 재생성한다.
- 실패 시 자동으로 DB를 초기화하거나 덮어쓰지 않는다. Spark(`/home/data/dev-agent-local-llm`)에서 직접 소스를 수정하지 않는다.

## 4. 임시 DGX Self-Hosted CI (`CI_RUNNER_MODE=dgx`)

GitHub Actions 한도 초과 시 저장소 변수 `CI_RUNNER_MODE=dgx`로 `self-hosted, Linux, ARM64, dev-agent-ci-dgx` 실행기(`/home/data/.local/share/dev-agent-ci/`)에서 순차 실행한다. 이 기간에는 Windows PowerShell 5.1 호환성이 미검증 상태이며, 한도 복구 후 `gh variable delete CI_RUNNER_MODE`로 복원하고 Windows 포함 전체 CI를 재실행한다.

```bash
# 실행기가 없고 진행 중인 CI job도 없을 때만 시작
cd /home/data/.local/share/dev-agent-ci/runner-linux
export PATH=/home/data/.local/share/dev-agent-ci/powershell:/home/data/.local/share/dev-agent-ci/gh/bin:$PATH
nohup systemd-run --user --scope --unit=dev-agent-ci-runner \
  -p CPUQuota=200% -p MemoryMax=6G -p TasksMax=512 \
  ./run.sh > ../runner-listener.log 2>&1 < /dev/null &
```
