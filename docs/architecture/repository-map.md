# 저장소 기능 · 경계 · 검증 지도

코드를 찾기 전에 이 표에서 **담당 경로 → 허용 의존성 → 검증 명령**을 바로 확인한다.

## 1. 도메인 엔진별 코드 및 검증 매핑

| 영역 | 백엔드 (`src/backend/dev_agent/`) | 프런트엔드 (`src/frontend/src/`) | 단위·통합 검증 명령 |
| --- | --- | --- | --- |
| 요구사항 · 인터뷰 | `engines/requirements/conversation/` | `main.jsx` (프로젝트·챗) | `tests/backend/unit/requirements/test_interview.py` · `test-interview.sh` |
| 요구사항 · 명세·승인 | `engines/requirements/specification/` | `engines/requirements/specification/` | `tests/backend/unit/requirements/test_{requirements,approval}.py` · `npm --prefix src/frontend test` |
| 개발 · 코드 생성·자산 | `engines/development/generation/` | `engines/development/generation/` | `tests/backend/unit/development/test_{generation,ui_assets,official_docs}.py` · `test-interview.sh` |
| 개발 · 격리 실행 | `engines/development/execution/` | `engines/development/execution/` | `tests/backend/unit/development/test_{execution,day1}.py` · `test-code-runner.sh` |
| QA · 독립 검증·차세대 QA | `engines/qa/{verification,next,runner}/` | `engines/qa/{verification,next}/` | `tests/backend/unit/qa/test_*.py` · `tests/runtime/` · `test-interview.sh` |
| QA · 미리보기·납품 | `engines/qa/delivery/` | `engines/qa/delivery/` | `tests/backend/unit/qa/test_delivery.py` · `test-preview-dns.sh` · `test-interview.sh` |
| 공통 플랫폼 · 모델·상태 | `platform/{models,shared}/`, `main.py` | `platform/{models,dashboard,shared}/`, `main.jsx` | `tests/backend/unit/platform/` · `test-foundation.sh` · `test-model-lifecycle.sh` |

## 2. 기계적으로 강제되는 의존성 규칙 (`scripts/check-guardrails.py`)

```text
main.py / wiring.py / application / main.jsx
  ├──▶ engines/qa ──▶ engines/development ──▶ engines/requirements
  └──────────────────────────▶ platform/* (engines·main import 절대 금지)
```

- 화살표는 import 방향이다. 업무는 요구사항 → 개발 → QA 순으로 진행한다. 백엔드의 초기화 순서는 `wiring.py`, 작업 잠금 정책과 삭제 순서는 `application/projects.py`, 생성본·실행 기록 쓰기는 `engines/development/storage.py`에서 관리한다.
- `platform/*`는 `engines/*`·`main`·`wiring`·`application`을 import할 수 없다.
- 역방향 엔진 import(`requirements → development|qa`, `development → qa`)는 0건으로 유지되며 CI([architecture-ratchet.json](../../config/architecture-ratchet.json))에서 즉시 차단된다.
- `src/backend/dev_agent/`는 클라우드 AI SDK(`CORE-005`), `tests/*`, 그리고 `platform/models/model_manager.py` 외 `docker` 호출을 포함할 수 없다.

## 3. 스크립트 · 설정 · 문서 지도

- `scripts/check-decisions.ps1` + `scripts/check-guardrails.py`: PR 필수 정적 가드레일(결정 ID, 문법, 격리, 경계, 문서 예산·링크).
- `scripts/verify-and-collect.py`: 변경 도메인 자동 판별 → 검증 실행·라이브 표면 관측 → JSON/PR Markdown 증거 번들 생성.
- `scripts/eval/run-eval.py` + `config/evals/eval-001-cases.json`: `EVAL-001` 4단계(dev/eval 분리) 로컬 모델 자동 벤치마크 및 기준선 회귀 비교.
- `scripts/runtime/{session,execution,verification,qa-next,preview,shared}/`: 호스트 작업자 및 통합 개발 세션(`start-development.sh`).
- `scripts/deploy/`, `scripts/models/`, `scripts/*.ps1`: 8080 운영 배포, DGX 모델 진단, 팀 Git·워크트리 자동화.
- `tests/{backend,frontend,e2e,runtime,runners}/`: 도메인별 단위 테스트 및 Docker 실행 오케스트레이터(`tests/runners/test-*.sh`).
- `config/{compose,browser,qa,model-manager}/` + `config/architecture-ratchet.json`: 컨테이너·QA 이미지·모델 관리기·경계 부채 설정.
- `docs/planning/`: 불변 결정·목적·로드맵·평가 기준(5개). `docs/operations/`: 통합 운영 런북(3개).
- 런타임 산출물·잠금·공식 문서 캐시는 저장소 밖 외부 작업 공간(`DEV_AGENT_WORKSPACE_ROOT`, `OFFICIAL_DOCS_DIR`)에 둔다.
