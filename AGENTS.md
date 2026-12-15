# 구현 에이전트 작업 지침

## 답변 스타일

- 답변 전에 [Attention-kind 답변 스타일](attention-kind.md)을 읽고 적용한다. 답변 언어는 사용자의 요청을 따르며, 스타일 규칙은 이 문서의 작업·검증·승인 절차를 대체하지 않는다.

## 팀 공통 구현·검증 원칙

- 첫 KCI 논문 초안을 우선한다. 연구 작업 전 [RESEARCH-001](docs/planning/research-principles.md)과 [로드맵](docs/planning/next-week-roadmap.md)을 읽는다. 연구자가 한 사례의 입력·정답·실행 증거·채점·집계를 직접 대조할 수 있게 설명하고, 확인한 결과와 계획·가정을 구분한다. 검사 작성은 연구자에게 넘기지 않는다.
- 제품 작업은 [PURPOSE-001](docs/planning/project-purpose.md)의 세 역할·다섯 화면과 [DEV-001](docs/planning/interview-decisions.md#dev-001--개발자-1인-사용-우선)의 단일 사용자 기준을 따른다. 제품 완성과 웹 UI 통합은 논문의 선행 조건이 아니다.
- [EVAL-001](docs/planning/staged-app-evaluation.md)은 제품 기능 점검과 API 문서·키 경계에 적용한다. 연구용 QA 모델 교체는 CORE-005의 예외 범위에서만 허용한다. 운영 작업은 현재 연구나 제품 사용을 막는 문제에 필요한 범위로 제한한다.

- 개선 계획 수립·설계·코드·프롬프트·평가 변경 전에 [평가 과제 특화 개선 금지](docs/agent-guidelines/generalizable-improvements.md)를 읽고 적용한다. 특정 검증만 통과시키는 특례·정답 주입·사용자 검사 작성 전가를 계획하거나 구현하지 않는다. 일반 원인·공통 해결 원리·책임/정보 경계·독립 판별 방법을 먼저 기록하며 금지 위반 제안은 폐기한다.
- 코드 작성·리뷰·리팩터링 전에 [Karpathy Guidelines](docs/agent-guidelines/karpathy-guidelines.md)를 읽고 적용한다. 불확실한 가정을 드러내고 요청에 필요한 최소한의 변경만 수행한다.
- 완료·수정 성공·검사 통과를 보고하거나 커밋·PR을 만들기 전에 [Verification Before Completion](docs/agent-guidelines/verification-before-completion.md)을 읽고 적용한다. 현재 변경에 대한 검증 명령을 실제 실행하고 결과·종료 코드를 확인한 뒤 증거와 함께 보고한다.
- 개인 스킬 설치 여부와 관계없이 저장소에 포함된 위 문서를 공통 기준으로 사용한다. 기존 핵심 결정, Docker 실행 환경, 승인·Git 절차를 함께 따른다. 단순 문서 변경은 문서에 맞는 검사를 수행하며 제품 동작 검증으로 확대 해석하지 않는다.
- 에이전트가 AGENTS.md를 자동으로 읽지 않으면 도구의 프로젝트 지침에 이 파일을 연결한다. 팀원별 적용 방법과 한계는 [공통 지침 안내](docs/agent-guidelines/README.md)를 참고한다.

## Operational Commands

저장소 루트에서 실행한다. macOS·Linux의 PowerShell 7에서는 아래 `powershell`을 `pwsh`로 바꿔 같은 스크립트를 실행한다. Publish·테스트의 하위 검사는 현재 PowerShell 실행 파일을 재사용한다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-decisions.ps1
git diff --check
git status --short
```

최소 서비스 명령과 버전은 [운영 문서](docs/operations/foundation.md)를 따른다. 제품 검사는 Docker 환경에서 `bash scripts/tests/test-foundation.sh`로 실행한다.

## Docker 개발 환경

- 이 저장소의 백엔드·프런트엔드·데이터 서비스는 Docker Compose를 공통 개발 실행 환경으로 사용한다. Dockerfile과 Compose 설정은 기능 구현에 맞춰 추가하며, 개발 PC의 개별 Python·Node·DB 설치에 의존하지 않도록 한다.
- 코드 편집, Codex 사용, Git 작업과 기존 저장소 관리 스크립트는 호스트에서 수행할 수 있다. 제품 빌드·실행·테스트의 기준 환경은 컨테이너로 맞춘다.
- 먼저 백엔드·프런트엔드의 최소 실행과 PostgreSQL 연결을 구성하고, ChromaDB 등은 사용하는 기능을 구현할 때 추가한다. 세부 구성은 구현하면서 결정한다.
- 공통 설정은 공유하고 환경별 주소·포트·경로는 환경 변수 또는 Compose 추가 설정으로 분리한다. 특정 PC의 절대 경로를 공통 설정에 고정하지 않는다. 필요한 변수는 비밀값 없는 .env.example로 안내한다.
- 런타임·이미지·의존성 버전을 기록하고 재현 가능하게 관리한다. 실제 확인한 Docker·Compose 버전과 실행·종료·로그·테스트 명령을 해당 영역 지침에 기록한다. 아직 없는 명령을 동작하는 것으로 안내하지 않는다.
- 모델 서버는 보유 DGX의 실행 환경에서 별도로 구성하고 백엔드가 설정된 주소로 연결한다. CORE-005의 로컬 추론·지정 모델 조건을 유지하며, 개발 PC마다 모델 설치를 요구하지 않는다.
- 이 방침은 저장소 개발 환경에 관한 것이다. 제품이 생성한 고객 앱의 실행 격리 요구사항은 별도로 구현·검증한다. 인프라 세부 지침은 [infra/AGENTS.md](infra/AGENTS.md)를 따른다.

## 팀 Git 자동화

- 저장소 변경 요청은 작업 브랜치 생성 → 검사 → 커밋·푸시 → PR → 검사 통과 후 자동 병합 → 브랜치 정리까지 수행한다는 상시 승인이다. 사용자가 범위를 제한하면 그 지시를 우선한다. 조회·인터뷰만 하는 작업에는 브랜치를 만들지 않는다.
- 파일 변경 전에 상태를 확인하고 `scripts/team-workflow.ps1 -Action Start -Name <작업명>`을 실행한다. 기존 작업을 계속할 때는 해당 브랜치와 PR을 확인하고 재사용한다. `main`에서 수정하거나 직접 푸시하지 않는다.
- 각자 별도 clone을 사용한다. 같은 PC의 동시 작업은 별도 worktree로 격리하고, 다른 작업자의 브랜치·변경을 임의로 수정하거나 삭제하지 않는다.
- 완료 시 작업 파일만 명시적으로 stage하고 diff를 검토한다. PR 본문 파일은 저장소 밖 임시 파일로 작성한 뒤 `-Action Publish -Title <제목> -BodyFile <절대경로>`로 커밋·푸시·PR 생성/갱신·자동 병합을 수행한다. 생성한 PR은 Codex 채팅에 연결한다.
- 필수 검사의 실제 결과와 PR 병합 상태를 확인한다. main이 앞서면 작업 브랜치에 `origin/main`을 merge하고 검사·푸시를 다시 수행한다. 충돌 시 의미를 확인하여 해결하며 강제 푸시나 보호 우회를 하지 않는다.
- 병합이 확인되면 `-Action Complete -PullRequest <번호>`로 로컬 정리를 수행한다. 세션이 끝나 대기 중이면 PR URL과 상태를 남기고 다음 작업 전 정리를 재개한다. 미병합 브랜치는 삭제하지 않는다.
- 필수 검사의 실패·누락·취소·건너뜀은 통과가 아니다. 기능 구현 시 실제 기능 테스트를 CI와 최종 판정 및 GitHub 필수 검사에 연결한다. 현재 문서·공백 검사로 기능 준수를 주장하지 않는다.
- 이 자동 병합 정책은 이 저장소의 핵심 결정 변경 확인을 대신하지 않는다. CORE-004의 고객 요구사항 승인과 CORE-006의 운영자 확인·납품 승인은 제품에 구현할 기능으로 별도 유지한다.
- 상세 절차와 복구는 [팀 Git 운영](docs/operations/spark-github.md)을 따른다.

## Golden Rules

- 권한·보호 기능·실행 환경 오류로 막히면 우회나 대체 경로를 바로 적용하지 않는다. 원인·방법·영향을 설명하고 사용자 승인을 받은 뒤 진행한다. 기존 승인은 명시적으로 허용한 범위에서만 재사용한다.

- 변경 전에 `docs/planning/core-decisions.md`와 `docs/planning/interview-decisions.md`를 읽는다.
- 해당 작업에 적용되는 결정 ID와 확인 방법을 정한다. 대화 기억만으로 요구사항을 복원하지 않는다.
- 핵심 결정과 충돌하는 작업은 그 부분만 중단하고 이유·영향·대안을 사용자에게 설명한다. 핵심 결정 변경에는 사용자 확인이 필요하다. 관련 없는 작업은 계속할 수 있다.
- 파일 구성, 내부 함수, 핵심 원칙에 영향을 주지 않는 도구 선택은 자율적으로 진행한다. 중요한 선택은 작업 기록에 남긴다.

### Immutable 결정 참조

- 결정 ID: CORE-001, CORE-002, CORE-003, CORE-004, CORE-005, CORE-006, CORE-007. 기준 원본은 [핵심 설계 결정](docs/planning/core-decisions.md)이다. 이 파일에서 중복 정의하거나 다르게 해석하지 않는다.
- 이 파일은 저장소 개발 규칙이다. 핵심 결정과 인터뷰 결정은 제품에 구현·검증할 시스템 요구사항으로 참조하며, Codex 자신의 작업 제한으로 자동 적용하지 않는다. 고객 앱별 업무 요구사항은 해당 프로젝트에서 관리한다.

### 구현 완료 전

- 기능 구현 작업은 `docs/implementation/TEMPLATE.md`를 복사해 작업 기록을 작성한다. 적용 결정 ID, 변경 내용, 실제 확인 결과, 미완료 사항을 남긴다. 단순 문서·서식 변경에는 별도 기록이 필수는 아니다.
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-decisions.ps1`을 실행한다.
- 관련 기능을 구현할 때 결정 기록의 자동 검사 후보를 실제 동작 테스트로 추가하고 실행한다. 문서 검사만으로 기능 준수를 주장하지 않는다.
- 실패한 검사나 미확인 항목을 통과로 기록하지 않는다. 핵심 규칙 위반이 있으면 해당 작업을 완료로 처리하지 않는다.
- 최종 보고에 관련 결정 ID, 검증 결과, 남은 한계를 간단히 명시한다.
- 제품 변경 완료 보고에는 PR 병합과 8080 운영 배포 상태를 구분해 기록한다. 사용자가 운영 반영을 요청한 작업은 [8080 배포 절차](docs/operations/spark-github.md#8080-운영-반영과-완료-보고)에 따라 DB 보존·화면/API 버전·실제 사이트까지 확인한다. 테스트 인스턴스만 갱신하고 운영 반영 완료로 보고하지 않는다.
- 검사를 통과시키려고 핵심 원칙·기대 결과를 약화하거나 검사를 제거하지 않는다. 승인된 변경은 근거와 변경 이력을 기록하고 관련 문서와 검사를 함께 갱신한다.
- 일반성 개선을 주장할 때는 위 지침의 검토와 다른 유형의 실제 판별·회귀 결과를 제시한다. 알려진 평가에 특화된 처방은 다른 검사가 통과해도 허용하지 않는다. 자료 분리 없이 블라인드 평가를 주장하거나 미검증을 범용 개선 완료로 보고하지 않는다.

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
