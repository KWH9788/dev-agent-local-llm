# Backend 작업 지침

FastAPI · PostgreSQL · LangGraph 기반 도메인 엔진(`engines/{requirements,development,qa}`)과 공통 플랫폼(`platform/`)을 구현한다.

## 핵심 경계

- **의존성 방향**: `main.py` → `engines/*` → `platform/*`, 엔진 간에는 `requirements → development → qa` 단방향만 허용한다(`scripts/check-guardrails.py` 강제).
- **형식·버전 검증**: 인계 문서 스키마·버전·승인본 대조는 프롬프트에 맡기지 않고 코드 레벨에서 검증한다.
- **격리 경계**: API 컨테이너(`engines/*`, `main.py`)는 Docker 소켓·CLI를 직접 호출하지 않는다. 격리 실행·QA·미리보기는 `scripts/runtime/` 호스트 작업자가 담당한다.
- **증거 분리**: 모델 응답, 실제 실행 로그/종료 코드, 사람의 승인 기록을 구분해 저장하고 실패 상태를 보존한다.

## 검증 명령

- 정적 가드레일·린트: `python3 scripts/check-guardrails.py` · `ruff check src/backend tests/backend scripts`
- 통합·단위(Docker): `bash tests/runners/test-foundation.sh` · `bash tests/runners/test-interview.sh` · `bash tests/runners/test-code-runner.sh`
- 상세 운영: [runtime-and-testing.md](../../docs/operations/runtime-and-testing.md)
