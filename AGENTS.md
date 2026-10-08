# 구현 에이전트 작업 지침

## Operational Commands

저장소 루트에서 실행한다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-decisions.ps1
git diff --check
git status --short
```

제품 빌드·실행·테스트 명령과 패키지 관리자는 미구현·미선정 상태다. 최초 구현 시 실제 확인한 명령과 버전을 해당 영역 지침에 기록한다.

## 팀 Git 자동화

- 저장소 변경 요청은 작업 브랜치 생성 → 검사 → 커밋·푸시 → PR → 검사 통과 후 자동 병합 → 브랜치 정리까지 수행한다는 상시 승인이다. 사용자가 범위를 제한하면 그 지시를 우선한다. 조회·인터뷰만 하는 작업에는 브랜치를 만들지 않는다.
- 파일 변경 전에 상태를 확인하고 `scripts/team-workflow.ps1 -Action Start -Name <작업명>`을 실행한다. 기존 작업을 계속할 때는 해당 브랜치와 PR을 확인하고 재사용한다. `main`에서 수정하거나 직접 푸시하지 않는다.
- 각자 별도 clone을 사용한다. 같은 PC의 동시 작업은 별도 worktree로 격리하고, 다른 작업자의 브랜치·변경을 임의로 수정하거나 삭제하지 않는다.
- 완료 시 작업 파일만 명시적으로 stage하고 diff를 검토한다. PR 본문 파일은 저장소 밖 임시 파일로 작성한 뒤 `-Action Publish -Title <제목> -BodyFile <절대경로>`로 커밋·푸시·PR 생성/갱신·자동 병합을 수행한다. 생성한 PR은 Codex 채팅에 연결한다.
- 필수 검사의 실제 결과와 PR 병합 상태를 확인한다. main이 앞서면 작업 브랜치에 `origin/main`을 merge하고 검사·푸시를 다시 수행한다. 충돌 시 의미를 확인하여 해결하며 강제 푸시나 보호 우회를 하지 않는다.
- 병합이 확인되면 `-Action Complete -PullRequest <번호>`로 로컬 정리를 수행한다. 세션이 끝나 대기 중이면 PR URL과 상태를 남기고 다음 작업 전 정리를 재개한다. 미병합 브랜치는 삭제하지 않는다.
- 필수 검사의 실패·누락·취소·건너뜀은 통과가 아니다. 기능 구현 시 실제 기능 테스트를 CI와 최종 판정 및 GitHub 필수 검사에 연결한다. 현재 문서·공백 검사로 기능 준수를 주장하지 않는다.
- 이 자동 병합 정책은 CORE-004의 핵심 결정·요구사항 승인과 CORE-006의 운영자 확인·납품 승인을 대신하지 않는다.
- 상세 절차와 복구는 [팀 Git 운영](docs/operations/spark-github.md)을 따른다.

## Golden Rules

- 권한·보호 기능·실행 환경 오류로 막히면 우회나 대체 경로를 바로 적용하지 않는다. 원인·방법·영향을 설명하고 사용자 승인을 받은 뒤 진행한다. 기존 승인은 명시적으로 허용한 범위에서만 재사용한다.

- 변경 전에 `docs/planning/core-decisions.md`와 `docs/planning/interview-decisions.md`를 읽는다.
- 해당 작업에 적용되는 결정 ID와 확인 방법을 정한다. 대화 기억만으로 요구사항을 복원하지 않는다.
- 핵심 결정과 충돌하는 작업은 그 부분만 중단하고 이유·영향·대안을 사용자에게 설명한다. 핵심 결정 변경에는 사용자 확인이 필요하다. 관련 없는 작업은 계속할 수 있다.
- 파일 구성, 내부 함수, 핵심 원칙에 영향을 주지 않는 도구 선택은 자율적으로 진행한다. 중요한 선택은 작업 기록에 남긴다.

### Immutable 결정 참조

- 결정 ID: CORE-001, CORE-002, CORE-003, CORE-004, CORE-005, CORE-006, CORE-007. 기준 원본은 [핵심 설계 결정](docs/planning/core-decisions.md)이다. 이 파일에서 중복 정의하거나 다르게 해석하지 않는다.
- 기존 인터뷰의 실행 격리·외부 접근·초기 운영·시연 범위 조건도 준수한다.

### 구현 완료 전

- 기능 구현 작업은 `docs/implementation/TEMPLATE.md`를 복사해 작업 기록을 작성한다. 적용 결정 ID, 변경 내용, 실제 확인 결과, 미완료 사항을 남긴다. 단순 문서·서식 변경에는 별도 기록이 필수는 아니다.
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-decisions.ps1`을 실행한다.
- 관련 기능을 구현할 때 결정 기록의 자동 검사 후보를 실제 동작 테스트로 추가하고 실행한다. 문서 검사만으로 기능 준수를 주장하지 않는다.
- 실패한 검사나 미확인 항목을 통과로 기록하지 않는다. 핵심 규칙 위반이 있으면 해당 작업을 완료로 처리하지 않는다.
- 최종 보고에 관련 결정 ID, 검증 결과, 남은 한계를 간단히 명시한다.
- 검사를 통과시키려고 핵심 원칙·기대 결과를 약화하거나 검사를 제거하지 않는다. 승인된 변경은 근거와 변경 이력을 기록하고 관련 문서와 검사를 함께 갱신한다.

## Project Context

목표와 현재 구현 상태는 [README](README.md)를 참조한다.
계획 기술: FastAPI, React, LangGraph, LangChain, PostgreSQL, ChromaDB.

## Standards & References

- 기존 영역의 구현 관례를 따른다. 최초 구현에서 정한 관례·도구·명령은 확인 후 기록한다.
- Git 운영은 [운영 문서](docs/operations/spark-github.md)를 따른다. 새 브랜치가 필요하면 `codex/` 접두사를 사용하고 커밋 메시지는 변경 목적을 간결하게 적는다. 커밋·푸시·PR·자동 병합 권한은 위 팀 Git 자동화 범위를 따른다.
- Maintenance Policy: 규칙과 코드가 어긋나면 차이와 수정안을 제시한다. 핵심 원칙 변경과 세부 지침 보완을 구분하여 위 변경 권한을 따른다.
- 모든 AGENTS.md는 500줄 미만으로 유지한다. 기존 문서는 복사보다 링크하고 새 하위 지침은 기술·책임 경계에만 추가한다. 같은 위치의 CLAUDE.md에 `@AGENTS.md`를 연결한다.

## Context Map

- **[API·에이전트·워크플로 구현](backend/AGENTS.md)** — 문서 인계와 실행 상태를 구현할 때.
- **[인터뷰·승인·검증 화면](frontend/AGENTS.md)** — 상태와 검증 증거를 표시할 때.
- **[모델 서빙·컨테이너·장비 구성](infra/AGENTS.md)** — 실행 환경과 격리를 구성할 때.
