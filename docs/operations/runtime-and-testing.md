# 서비스 실행 · 작업자 · 테스트 운영

단일 사용자 개발 세션, Docker Compose 서비스, 호스트 작업자, 검증 러너 명령을 한곳에서 관리한다.

## 1. 기본 개발 세션 실행

저장소 루트에서 `.env.example`을 `.env`로 복사하고 `POSTGRES_PASSWORD`를 설정한다. 로그인 기능이 없으므로 공개 인터넷에 노출하지 않는다 (`BIND_ADDRESS` 기본값 `127.0.0.1`, DB/API 호스트 포트 미개방).

```bash
# 전체 앱 + 실행·독립 QA·미리보기 호스트 작업자 통합 시작 (Ctrl+C는 작업자만 종료, 앱·DB 보존)
bash scripts/runtime/session/start-development.sh

# 최소 Docker Compose 제어 (일상 종료에 --volumes 금지)
docker compose --env-file .env -f config/compose/compose.yaml config --quiet
docker compose --env-file .env -f config/compose/compose.yaml up -d --build --wait --wait-timeout 180
docker compose --env-file .env -f config/compose/compose.yaml ps
docker compose --env-file .env -f config/compose/compose.yaml logs --tail 100
docker compose --env-file .env -f config/compose/compose.yaml down
```

- **기본 진입 화면**: `/`는 프로젝트 선택(`UI_HOME=projects`). 상황판을 첫 화면으로 쓸 때만 `.env`에 `UI_HOME=status` 지정 후 프런트엔드 재빌드.
- **병렬 워크트리 격리**: clone/worktree마다 `COMPOSE_PROJECT_NAME`, `HTTP_PORT`, `PREVIEW_PORT`, `DEV_AGENT_WORKSPACE_ROOT`, `OFFICIAL_DOCS_DIR`를 다르게 설정한다.
- **QA 이미지 사전 빌드** (기본 `QA_NEXT_ACTIVE=1`; 구형 QA 복구 시 `.env`에 `QA_NEXT_ACTIVE=0`):

```bash
docker build -f config/qa/NextBrowser.Dockerfile -t qa-next-browser:local .
docker build -f config/qa/NextHurl.Dockerfile -t qa-next-hurl:local .
```

- **Tailscale 미리보기 DNS** (`PREVIEW_TAILNET_CLIENTS=all`은 Linux `tailscale0` 사설 IPv4만 허용):

```bash
export PREVIEW_DNS_ADDRESS=$(tailscale ip -4)
docker compose -p dev-agent-preview-dns -f config/compose/preview-dns.yaml up -d --build
```

## 2. 필수 검증 러너

제품 빌드·테스트는 컨테이너 기준으로 실행한다. 포트가 미지정이면 테스트 러너가 빈 루프백 포트를 자동 배정한다.

| 검증 대상 | 명령 | 검증 내용 |
| --- | --- | --- |
| 정적 가드레일 · 결정 구조 | `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-decisions.ps1` | CORE ID, Python 문법, 도메인 경계, CORE-005/Docker 격리, 문서 예산·링크 |
| 백엔드 · 프런트엔드 정적 린트 | `ruff check src/backend tests/backend scripts` · `npx --yes oxlint@1.100.0 -c .oxlintrc.json --deny-warnings src/frontend/src tests/frontend` | Python(`ruff.toml`) 및 JS/JSX(`.oxlintrc.json`) 버그·미사용·React 핵심 규칙 차단 |
| 통합 검증 · 증거 수집 | `python scripts/verify-and-collect.py --mode quick [--probe-url URL]` | 변경 도메인 판별 → 정적·단위·(full 시 Docker) 검증 + 라이브 표면 관측 → `evidence.json`/`pr-evidence.md` 생성 |
| DGX 실행 전 검사 | `python scripts/eval/run-eval.py --check-host` | 세션 시작 전 Compose 설정, 모델 주소·토큰 형식, QA 이미지와 복사할 소스 권한 확인 |
| EVAL-001 로컬 모델 벤치마크 | `python scripts/eval/run-eval.py --dgx --base-url URL --stages 1,2 --split dev --timeout 1800 [--compare BASE.json]` | DGX에서 단독 실행한다. 앱·API 리비전과 QA 모드를 확인한 후 모델 준비·추론 HTTP 시간 및 단계별 도달률을 기록한다. 다른 호스트에서는 `--dgx` 없이 호출하며 시간 분리는 미측정이다. |
| 기존 증거 재집계 | `python scripts/eval/run-eval.py --restore-archive ZIP --out NEW_DIR` | 승인 전 중단된 v1 증거의 문서 ID와 버전을 확인한다. 기존 결과는 덮어쓰지 않는다. |
| 미리보기 별도 판정 | `python scripts/eval/run-eval.py --preview-evidence FILE.json` | 독립 관측 배열에서 각 `id`의 `action_performed`, `expected`, `observed`를 대조한다. 차단·미확인·실패가 있으면 종료 1이며 자동 기준선에 합산하지 않는다. |
| 프런트엔드 단위 테스트 | `npm --prefix src/frontend test` | 요청 ID, 임시 편집 격리, 승인 버튼 비활성화 등 Node 내장 러너 |
| 최소 서비스 · DB 영속성 | `bash tests/runners/test-foundation.sh` | DB 연결·장애 503·복구·재생성 보존·프록시 (전용 `foundation-test*` 프로젝트) |
| 전체 제품 흐름 · 독립 QA | `bash tests/runners/test-interview.sh` | 인터뷰·편집·승인·코드 생성·격리 실행·독립 QA·3회 수정 한도·미리보기·ZIP |
| 생성 코드 격리 러너 | `bash tests/runners/test-code-runner.sh` | 외부 네트워크 차단, 쓰기·경로·자원 제한, import 서버 차단 |
| 모델 자동 전환 (CPU 모형) | `bash tests/runners/test-model-lifecycle.sh` | 문서↔코드 자동 준비·재사용·실패 복구 (Docker Compose 제어) |
| 미리보기 DNS | `bash tests/runners/test-preview-dns.sh` | Tailscale 미리보기 DNS 범위 및 전송 검사 |
| 팀 Git 스크립트 | `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test-team-workflow.ps1` | 브랜치·worktree·Publish·Complete 안전성 |

- 실기 모델 인터뷰 검증: `TEST_LIVE_MODEL=1 DOCUMENT_MODEL_URL=http://100.120.80.79:8000/v1 DOCUMENT_MODEL_ALLOWED_IP=100.120.80.79 bash tests/runners/test-interview.sh`
- 수동 옵트인 회귀(기본 PR CI 제외): `RUN_LEGACY_BROWSER_BASELINE=1`, `QA_REPEAT=1`, `RUN_LEGACY_QA_PROTOTYPES=1`, `RUN_PUBLIC_DATA_TESTS=1`

## 3. 개별 작업자 · 진단 도구

통합 세션(`start-development.sh`)이 작업자를 자동 기동하므로 아래 명령은 진단 전용이다. API 컨테이너와 생성 앱에는 Docker 소켓·SSH 키를 전달하지 않는다.

```bash
# 격리 실행 / 검증 개별 작업자
bash scripts/runtime/execution/execution-worker.sh "${DEV_AGENT_WORKSPACE_ROOT:-/tmp/dev-agent-workspace}/execution"
bash scripts/runtime/verification/verification-worker.sh "${DEV_AGENT_WORKSPACE_ROOT:-/tmp/dev-agent-workspace}/verification"

# 공식 API 문서 캐시 갱신 (필요 시)
PYTHONPATH=src/backend python3 -m dev_agent.engines.development.generation.official_docs \
  --cache "$OFFICIAL_DOCS_DIR/world-bank.json" refresh

# 24시간 연속 관찰 (EVIDENCE_DIRECTORY는 매번 새 절대 경로)
export EVIDENCE_DIRECTORY=/absolute/path/to/new-observation && mkdir -p "$EVIDENCE_DIRECTORY"
docker compose --env-file .env -f config/compose/compose.yaml -f config/compose/observe.yaml up -d observer
```

## 4. 확인된 기준 버전

이미지 digest, `src/backend/requirements.lock`, `src/frontend/package-lock.json`으로 버전을 고정한다.
Spark 확인(2026-10-14): ARM64 Ubuntu 24.04.5, Docker 29.6.2, Compose 5.2.0, Python 3.12.15, Node 22.23.3, npm 10.9.9, PostgreSQL 17.11, nginx 1.30.5.
