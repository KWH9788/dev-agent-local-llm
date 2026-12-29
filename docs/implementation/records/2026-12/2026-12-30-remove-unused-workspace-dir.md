# 구현 작업 기록

## 적용 결정

- **CORE-001~007, DEV-001**: 제품 핵심 원칙·격리 경계·공식 문서 읽기 전용 마운트 정책은 유지하고, 외부 워크트리 작업 공간 분리 이후 저장소 내부에 불필요하게 남아 있던 빈 `workspace/` 추적 폴더를 제거했다.
- **TEAM-001~005**: 저장소 내부 런타임 오염과 병합 충돌 요인을 줄이고 팀 Git 자동화 절차를 따랐다.

## 변경 내용

### 일반성 검토 (`docs/agent-guidelines/generalizable-improvements.md`)

1. **일반적인 실패 원인**: 호스트 런타임 공간을 저장소 밖(`DEV_AGENT_WORKSPACE_ROOT`, `OFFICIAL_DOCS_DIR`)으로 분리한 뒤에도 저장소 내부 `workspace/*/.gitkeep`과 `compose.yaml`의 상대 경로 bind mount 기본값(`../../workspace/official-docs`)이 남아 있었다. 폴더만 삭제하면 `OFFICIAL_DOCS_DIR` 미지정 시 Docker가 호스트 저장소 안에 root 소유의 `workspace/official-docs` 디렉터리를 자동 생성하는 문제가 발생한다.
2. **공통 해결 원리와 범위**: `workspace/`의 4개 `.gitkeep` 파일을 제거하고, `config/compose/compose.yaml`의 기본 마운트를 Docker named volume(`official_docs`)으로 전환해 `OFFICIAL_DOCS_DIR` 미지정 시 호스트 디렉터리를 만들지 않도록 했다. `OFFICIAL_DOCS_DIR` 지정 시에는 기존과 동일하게 외부 호스트 경로를 읽기 전용 bind mount한다. CI 세션 헬퍼(`tests/runners/lib/session.sh`)도 `DEV_AGENT_WORKSPACE_ROOT` 기본값을 `$scratch/workspace`로 격리했다.
3. **책임과 정보 경계**: 백엔드 `/official-docs` 읽기 전용 경계와 비추적 무시 규칙(`.gitignore` `/workspace/`)을 유지하며 사용자 수동 작업을 늘리지 않는다.
4. **독립 판별 방법**: `docker compose config --quiet` 양쪽 케이스(`OFFICIAL_DOCS_DIR` 미지정 및 외부 경로 지정), `bash -n`, `.sh` LF 검증, `check-decisions.ps1`, `test-team-workflow.ps1`, DGX PR CI 3종(`policy-and-lint`, `runtime-checks`, `required-checks`) 통과로 검증한다.
5. **미검증 항목**: Windows PowerShell 5.1 CI(임시 DGX 모드), 실제 DGX GPU 모델 추론, 8080 운영 서비스 배포는 범위 밖으로 미실행이다.

### 수정 파일

- 제거: `workspace/{artifacts,logs,official-docs,projects}/.gitkeep`
- `.gitignore`: `/workspace/` 단일 규칙으로 단순화
- `config/compose/compose.yaml`: `${OFFICIAL_DOCS_DIR:-official_docs}:/official-docs:ro` 및 `volumes.official_docs` 선언
- `tests/runners/lib/session.sh`: `DEV_AGENT_WORKSPACE_ROOT="${DEV_AGENT_WORKSPACE_ROOT:-$scratch/workspace}"` 적용
- 문서: `docs/architecture/repository-map.md`, `docs/operations/{code-generation,verification,worktree-workspace}.md`

## 검증 결과

- `git ls-files workspace/` 0건, `Test-Path workspace` = `False`.
- `tests/runners/lib/session.sh` LF 검증: CRLF 없음 (`False`).
- `bash -n` 전체 `.sh` 구문 검사: `BASH_SYNTAX_OK` (exit 0).
- `docker compose -f config/compose/compose.yaml config --quiet`:
  - `OFFICIAL_DOCS_DIR=""` (기본 named volume): exit 0.
  - `OFFICIAL_DOCS_DIR="C:/Users/김우현/dev-agent-workspace/runtime/workspace/official-docs"` (외부 bind mount): exit 0.
- `scripts/check-decisions.ps1`: PASS (exit 0).
- `scripts/test-team-workflow.ps1`: PASS (exit 0).
- `git diff --check`: exit 0.
- DGX PR CI (`policy-and-lint`, `runtime-checks`, `required-checks`): PR 발행 후 확인 예정.

## 미완료 및 열린 질문

- 8080 운영 서비스 배포는 이번 요청 범위 밖이며 미반영이다.
- 향후 공식 문서 캐시를 사용할 경우 `.env`에 `OFFICIAL_DOCS_DIR=<외부경로>`와 `WORLD_BANK_DOCS_CACHE=/official-docs/world-bank.json`을 함께 지정한다.
