# 구현 에이전트 작업 지침

규칙 문서를 늘리지 않는다. 반복되는 실수는 자연어 규칙 대신 `scripts/check-guardrails.py` 또는 테스트로 코드화해 CI에서 기계적으로 차단한다.

## 1. 불변 제품 결정 (변경 시 사용자 확인 필수)

아래는 제품 시스템이 강제할 요구사항이며, 에이전트 자신의 Git 절차와 구분한다. 원본: [core-decisions.md](docs/planning/core-decisions.md) · [project-purpose.md](docs/planning/project-purpose.md) · [interview-decisions.md](docs/planning/interview-decisions.md) · [staged-app-evaluation.md](docs/planning/staged-app-evaluation.md)

- **CORE-001 / CORE-002** — 역할 간 구조화·버전화된 문서 인계 및 요구사항·코드·검증 버전 추적.
- **CORE-003 / CORE-007** — 실행 증거 기반 결함 보고·수정·재검증, 동일 문제 자동 수정 최대 3회(초과 시 보류).
- **CORE-004 / CORE-006** — 승인본 임의 변경 금지, 자동 테스트 + 운영자 직접 확인 모두 통과 후 납품.
- **CORE-005** — 보유 장비(DGX) 로컬 추론만 사용, 고객 데이터 외부 전송·무단 모델 대체 금지.
- **DEV-001 / PURPOSE-001 / EVAL-001** — 연구자 1인 사용 우선, 3역할·5화면 흐름, 사용자에게 기술 검사 작성 전가 금지.

## 2. 기계적 가드레일 (PR 필수 검사)

커밋·PR 전에 반드시 실행해 통과(종료 코드 0)를 확인한다. macOS·Linux에서는 `powershell`을 `pwsh`로 바꾼다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-decisions.ps1
ruff check src/backend tests/backend scripts
npx --yes oxlint@1.100.0 -c .oxlintrc.json --deny-warnings src/frontend/src tests/frontend
git diff --check
```

`scripts/check-guardrails.py`가 아래 규칙을 자동 차단한다:
- Python 문법 오류 (`src/backend/`, `tests/backend/`, `scripts/`)
- `src/backend/dev_agent/` 내 클라우드 AI SDK import (`CORE-005`), `tests/`·`config/evals` 참조, API 컨테이너 내 `docker` 호출
- 도메인 의존성 역류 (`platform` → `engines`/`main`/`wiring` 금지, `requirements → development → qa` 역방향 import 0건 강제)
- 문서 비대화 (`AGENTS.md` ≤ 100줄, 하위 `AGENTS.md` ≤ 40줄, 전체 `.md` ≤ 20개, `docs/implementation/`·`docs/agent-guidelines/` 재생성 금지, 깨진 상대 링크 0개)

## 3. 변경 영역별 검증 우선 루프

"완료" 보고 전에 수정한 영역의 실제 명령을 실행하고 결과를 확인한다. 코드·테스트 매핑은 [repository-map.md](docs/architecture/repository-map.md) 참조.

- **통합 증거 수집 (PR 제출 전 권장)**: `python scripts/verify-and-collect.py --mode quick` (실서버 관측 포함 시 `--probe-url http://127.0.0.1:8080`, Docker 전체 회귀 시 `--mode full`)
- **EVAL-001 실기 벤치마크**: `python scripts/eval/run-eval.py --base-url http://127.0.0.1:8080 --stages 1,2 --split dev` (기준선 비교 `--compare <prev-report.json>`)
- **프런트엔드 (`src/frontend/`)**: `npm --prefix src/frontend test` (빌드 포함 검증은 Docker)
- **백엔드·기반 (`src/backend/`, `config/`)**: `bash tests/runners/test-foundation.sh` 및 `bash tests/runners/test-interview.sh`
- **실행 격리 / 모델 전환**: `bash tests/runners/test-code-runner.sh` · `bash tests/runners/test-model-lifecycle.sh`
- **팀 Git 스크립트 (`scripts/*.ps1`)**: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test-team-workflow.ps1`

## 4. 코드·평가·안전 원칙

- **최소 변경·가정 명시**: 요청 범위에 필요한 파일만 최소한으로 수정하고, 불확실한 가정과 미검증 항목을 숨기지 않는다.
- **평가 특화 금지**: 평가 과제명·정답·fixture 분기를 제품 코드/프롬프트에 넣지 않고 일반 원리로 해결한다.
- **권한·보호 우회 금지**: 권한·CI·실행 환경 오류 시 우회하지 않고 원인과 대안을 설명 후 사용자 승인을 받는다.
- **작업 이력**: 별도 `.md` 작업 기록을 만들지 않고 Git 커밋과 PR 본문에 목적·결정 ID·실행 증거·남은 한계를 남긴다.
- **답변 스타일**: [attention-kind.md](attention-kind.md) 적용(결론 우선·짧은 블록·경고 생략 금지).

## 5. Git · 배포 · 운영 참조

`main` 직접 수정 금지. `scripts/team-workflow.ps1`로 `Start` → 명시적 `git add` → `Publish`(PR·자동 병합) → 실제 `MERGED` 확인 후 `Complete`를 수행한다. PR 병합과 Spark 8080 운영 배포는 별도 보고한다.

- **실행·테스트**: [docs/operations/runtime-and-testing.md](docs/operations/runtime-and-testing.md)
- **로컬 모델·DGX**: [docs/operations/models-and-dgx.md](docs/operations/models-and-dgx.md)
- **팀 Git·워크트리·8080 배포**: [docs/operations/git-and-deploy.md](docs/operations/git-and-deploy.md)
- **영역 지침**: [Backend](src/backend/AGENTS.md) · [Frontend](src/frontend/AGENTS.md) · [Infra](config/AGENTS.md)
