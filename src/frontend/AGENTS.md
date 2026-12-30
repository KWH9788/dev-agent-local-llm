# Frontend 작업 지침

React 19 · Vite 8 기반 [PURPOSE-001](../../docs/planning/project-purpose.md) 5화면을 구현한다. 한 화면은 한 목적만 맡고 상태의 진실 원천은 백엔드 API다.

## 핵심 경계

- **의존성 방향**: `main.jsx` → `engines/*` → `platform/*` 단방향을 유지한다(`scripts/check-guardrails.py` 강제).
- **상태 정직성**: 예시/임시 데이터와 실제 검증 결과를 구분하고, 재접속 시 서버 상태로 복원한다. 과거 버전의 자동 통과를 현재 이행·운영자 확인으로 표시하지 않는다.
- **승인·권한**: 승인 버튼에는 대상 문서 버전을 명시하며, UI 비활성화가 서버 권한 검증을 대체하지 않는다.
- **컨테이너 빌드**: `package-lock.json`을 유지하고 호스트 `node_modules`를 컨테이너와 공유하지 않는다.

## 검증 명령

- 정적 린트·단위 테스트: `npx --yes oxlint@1.100.0 -c .oxlintrc.json --deny-warnings src/frontend/src tests/frontend` · `npm --prefix src/frontend test`
- 통합(Docker/nginx): `bash tests/runners/test-foundation.sh` · `bash tests/runners/test-interview.sh`
