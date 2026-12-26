# 구현 작업 기록 — 도메인 엔진 기반 폴더 구조 재설계

## 적용 결정

- **PURPOSE-001**: 문서·코드·검증(디버깅) 3대 에이전트 역할을 소스·화면·단위 테스트의 최상위 도메인 엔진(`engines/requirements`, `engines/development`, `engines/qa`)과 공통 기반(`platform`)으로 1:1 정렬한다.
- **CORE-001, CORE-002, CORE-004, CORE-005, CORE-006, CORE-007**: 기능 동작·승인 경계·로컬 모델 정책·3회 수정 제한을 변경하지 않고 파일 위치와 모듈 경로만 통일한다. `CORE-005` 모델 정책·관리자는 `platform/models/`에, `CORE-001·002` 산출물 계약과 DB·작업자 통신은 `platform/shared/`에 배치한다.
- **DEV-001**: 단일 사용자 전체 흐름과 Docker 개발 환경 구성을 유지한다.

## 변경 내용

1. **최상위 역할 분리**: 기존 11개 최상위 디렉터리 중 빈 예약 폴더(`configs/`, `data/`, `evals/`, `infra/{chroma,hosts,ollama,postgres}`)를 제거하고 `src/`, `tests/`, `docs/`, `config/`, `assets/`, `scripts/`, `workspace/`로 정리했다.
2. **백엔드·프런트엔드 도메인 엔진 1:1 통일**:
   - `backend/` → `src/backend/dev_agent/` 아래 `engines/requirements/{conversation,specification}`, `engines/development/{generation,execution}`, `engines/qa/{verification,next,runner,delivery}`, `platform/{models,shared}`로 재구성했다. `workflows/approval.py`는 `engines/requirements/specification/approval.py`로, `features/official_docs.py`는 `engines/development/generation/official_docs.py`로, `qa_engines.py`·`qa_runner.py`는 `engines/qa/runner/`로, `qa_next/`는 `engines/qa/next/`로 통합했다.
   - `frontend/` → `src/frontend/src/` 아래 동일한 `engines/{requirements,development,qa}` 및 `platform/{dashboard,models,shared}` 계층으로 정렬했다.
3. **테스트 통합**: 분산돼 있던 `backend/tests`, `frontend/tests`, `scripts/tests`, `scripts/runtime/test_*`, `infra/qa/test_browser.py`를 `tests/{backend,frontend,e2e,runtime,runners}`로 통합했다. `tests/backend/unit/`은 `requirements/`, `development/`, `qa/`, `platform/`으로 세분화했다. `tests/frontend/_loader.mjs`를 추가해 Node 22 ESM 환경에서 `src/frontend/node_modules` 패키지를 호스트와 Docker 모두에서 일관되게 해석하도록 했다.
4. **설정·인프라·CI·문서 경로 갱신**: `infra/`를 `config/`로 통합하고 루트 `.dockerignore`, `src/backend/Dockerfile`, `src/frontend/Dockerfile`, `config/compose/compose.yaml`, `config/qa/*.Dockerfile`, `config/browser/Dockerfile`, `.github/workflows/pr-checks.yml`, `scripts/runtime/*`, `scripts/models/install-model-manager.sh`, `AGENTS.md`, 하위 `AGENTS.md`, `docs/architecture/repository-map.md`, `docs/operations/*.md`의 경로 참조를 갱신했다.

일반성 검토(`docs/agent-guidelines/generalizable-improvements.md`): 본 작업은 평가 특화 분기나 프롬프트·판정 로직 변경 없는 순수 구조 재설계이며, 평가 자료와 제품 경로의 경계를 유지한다.

## 검증 결과

- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-decisions.ps1`: `PASS: decision documentation structure. Runtime compliance is not checked.` (exit 0)
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test-team-workflow.ps1`: `PASS: all workflow tests` (exit 0)
- `git diff --check`: 공백·줄바꿈 오류 0건 (exit 0)
- 정적 문법·임포트 검증(`py_compile` + AST 모듈 검증 + JS/JSX/Vite 상대 경로 검증): Python 164개 파일 컴파일 성공, `dev_agent.*`·`tests.*` 깨진 임포트 0건, JS/JSX 25개 파일 깨진 상대/Vite 임포트 0건 (exit 0)
- 프런트엔드 검증(`src/frontend`에서 `npm ci`, `npm test`, `npm run build`): 단위 테스트 20/20 통과, Vite 프로덕션 빌드(188 모듈) 성공 (exit 0)
- 호스트 실행 가능 Python 단위 테스트:
  - `test_qa_sandbox`, `test_qa_next_worker`: 9/9 통과 (exit 0)
  - `test_preview_wait.py`: 5/5 통과 (exit 0)
  - `test_qa_runner`, `test_next_planner`, `test_next_reports`, `test_next_http`, `test_worker_poll`, `test_official_docs`, `test_qa_engines`(비-Hurl 2건): 43/44 통과 (`test_hurl_binary` 1건은 Windows 호스트에 `hurl` 바이너리 미설치로 보류)
  - `test_qa_baseline.py`: 5/6 통과 (`test_host_sample` 1건은 Linux `/proc` 메모리 조회 필요)
- **미실행(Linux Docker CI 검증 대상)**: `tests/runners/test-foundation.sh`, `tests/runners/test-preview-dns.sh`, `tests/runners/test-interview.sh`, `tests/runners/test-code-runner.sh`, `tests/runners/test-model-lifecycle.sh`는 PR의 `foundation-runtime`·`interview-runtime` CI에서 실행·확인한다.

## 미완료 및 열린 질문

- Windows 호스트에서 실행할 수 없는 Linux Docker·PostgreSQL·Hurl·Playwright 기반 필수 검사(`foundation-runtime`, `interview-runtime`)는 PR 게시 후 CI 결과로 확인해야 한다.
- `src/frontend/src/main.jsx` 내부에 남아 있는 채팅 목록·대화 UI를 `engines/requirements/conversation/`으로 분리하는 코드 분해는 이번 구조 이동 범위에서 제외했으며 후속 작업으로 진행한다.
- 8080 운영 배포 반영은 별도 요청 대상이며 본 작업에는 포함하지 않는다.
