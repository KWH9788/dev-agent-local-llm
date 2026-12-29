# 저장소 안내 지도

최상위는 역할별로 분리(`src/`, `tests/`, `docs/`, `config/`, `assets/`, `scripts/`)하고, `src/`와 `tests/` 내부는 **요구사항·개발·QA 3대 도메인 엔진 + 공통 플랫폼** 구조로 백엔드·프런트엔드·테스트를 1:1로 맞춘다.

## 도메인 엔진에서 코드 찾기

| 엔진 · 기능 | 백엔드 (`src/backend/dev_agent/`) | 화면 (`src/frontend/src/`) | 주요 단위 검사 (`tests/backend/unit/`) |
| --- | --- | --- | --- |
| 요구사항 엔진 · 프로젝트·인터뷰 | `engines/requirements/conversation/` | `main.jsx`의 프로젝트·인터뷰 화면 | `requirements/test_interview.py` |
| 요구사항 엔진 · 명세 편집·승인 | `engines/requirements/specification/` (`service.py`, `approval.py`) | `engines/requirements/specification/` | `requirements/test_requirements.py`, `requirements/test_approval.py` |
| 개발 엔진 · 코드 생성·정적 자산·공식 문서 | `engines/development/generation/` | `engines/development/generation/` | `development/test_generation.py`, `development/test_ui_assets.py`, `development/test_official_docs.py` |
| 개발 엔진 · 격리 빌드·실행·실패 수정 | `engines/development/execution/` | `engines/development/execution/` | `development/test_execution.py`, `development/test_day1.py` |
| QA 엔진 · 독립 HTTP·브라우저 검사 | `engines/qa/verification/` (WebTestPilot 포함) | `engines/qa/verification/` | `qa/test_verification.py`, `qa/test_browser*.py`, `qa/test_qa_adapter.py` |
| QA 엔진 · 독립 QA 차세대 오케스트레이터 | `engines/qa/next/`, `engines/qa/runner/` | `engines/qa/next/` | `qa/test_next_*.py`, `qa/test_qa_engines.py`, `qa/test_qa_runner.py` |
| QA 엔진 · 미리보기·결함 제보·납품 | `engines/qa/delivery/` | `engines/qa/delivery/` | `qa/test_delivery.py` |
| 공통 플랫폼 · 모델 연결·준비·전환 | `platform/models/` | `platform/models/` | `platform/test_model_runtime.py` |
| 공통 플랫폼 · 상태 확인·산출물·통신 | `main.py`, `platform/shared/` | `platform/dashboard/`, `platform/shared/` | `platform/test_health.py`, `platform/test_worker_*.py` |

`main.py`와 `main.jsx`는 앱 진입점이다. 새 기능은 해당하는 도메인 엔진 폴더(`engines/requirements`, `engines/development`, `engines/qa`) 또는 공통 기반(`platform`)에 추가한다.

## 테스트·실행 도구 찾기

- `tests/backend/`: `unit/`(도메인 엔진별 단위·DB 경계 검사), `fixtures/`(합성 앱·공통 입력), `probes/`(실행 중 API·저장·브라우저 점검 도구).
- `tests/frontend/`: 공통 함수와 화면 구성 요소 검사. `src/frontend/`에서 `npm test`(Docker 프런트엔드 빌드 포함)로 실행한다.
- `tests/e2e/`: `session/` 개발 세션, `models/` 모델 준비·복구, `verification/` 브라우저 판별·기준선, `delivery/` 미리보기·납품 연결 검사.
- `tests/runtime/`: 호스트 작업자·샌드박스·WebTestPilot 브라우저 계약 검사(`test_qa_sandbox.py`, `test_qa_next_worker.py`, `test_qa_browser.py`).
- `tests/runners/`: `test-foundation.sh`, `test-interview.sh`(오케스트레이터), `test-code-runner.sh`, `test-model-lifecycle.sh`, `test-preview-dns.sh`와 공통 유틸(`lib/common.sh`, `lib/session.sh`), 도메인별 검사 스위트(`suites/host-session.sh`, `backend-unit.sh`, `qa-next.sh`, `core-api-and-execution.sh`, `verification-and-repair.sh`, `persistence-and-ui.sh`, `legacy-opt-in.sh`).
- `scripts/runtime/`: 역할별 하위 폴더로 분리 — `session/`(개발 세션 시작 `bash scripts/runtime/session/start-development.sh`), `execution/`(생성 코드 격리 실행·구문 검사), `verification/`(검증 작업자·레거시 HTTP/브라우저 프로브), `qa-next/`(기본 독립 QA 작업자·샌드박스), `preview/`(임시 미리보기 작업자·프록시), `shared/`(공통 백엔드 명령 브릿지·생성본 추출기).
- `scripts/deploy/`: 운영 8080 서비스 배포 도구(`deploy-service.sh`).
- `scripts/models/`: 모델 서비스 설치, 모델·캐시·클러스터 진단. 임의 모델 전환 전에 공용 DGX 사용 상태를 확인한다.
- `scripts/*.ps1`: 팀 Git·PR·보호 설정·문서 검사·워크트리 작업 공간 초기화(`init-worktree-workspace.ps1`). 저장소 작업 지침에서 직접 호출하는 기존 진입 경로를 유지한다. [워크트리 작업 공간 운영](../operations/worktree-workspace.md)

## 문서·설정·리소스·실행 데이터 찾기

- [README](../../README.md): 프로젝트 소개·현재 지원 범위·주요 실행 방법.
- [계획](../planning/): 목적·핵심 결정·인터뷰 결정·로드맵·평가 계획. CI 필수 결정 문서 위치를 유지한다.
- [운영](../operations/): 기능별 실행·진단·배포 절차.
- [구현 기록](../implementation/records/): 월별(`YYYY-MM`) 구현 기록. [템플릿](../implementation/TEMPLATE.md)으로 새 기록을 같은 월에 추가한다.
- `docs/implementation/evidence/`: 과거 실제 실행 증거. 기록과 함께 보존하며 모델 입력으로 사용하지 않는다.
- [에이전트 지침](../agent-guidelines/): 팀 공통 구현·검증 원칙. 각 영역의 `AGENTS.md`(`src/backend/AGENTS.md`, `src/frontend/AGENTS.md`, `config/AGENTS.md`)와 함께 적용한다.
- `config/`: `compose/`(Docker Compose), `browser/`(고정 Playwright·Chromium 이미지), `qa/`(Hurl·WebTestPilot QA 이미지), `model-manager/`(호스트 모델 관리자 설정). `.env.example`은 루트의 비밀값 없는 설정 안내다.
- `assets/`: 정적·평가 리소스 예약 위치.
- 런타임 산출물·공식 문서 캐시·개발 세션 잠금 파일은 저장소 밖 외부 작업 공간(`DEV_AGENT_WORKSPACE_ROOT`, `OFFICIAL_DOCS_DIR`)에 둔다. [워크트리 작업 공간 운영](../operations/worktree-workspace.md)

## 정리 기준

실제 파일이 없던 빈 예약 폴더(`configs/`, `data/`, `evals/`, `infra/{chroma,hosts,ollama,postgres}`, `workspace/`)를 제거했다. 수동 진단 도구와 과거 구현 기록·증거는 보존하며 실행 데이터·모델 가중치·비밀값은 정리 대상으로 다루지 않는다.
