# 로컬 LLM 자동 개발 시스템

사용자 한 명이 요구사항 분석·코드 생성·디버깅 로컬 에이전트로 웹앱을 만들고 실행 결과를 확인하는 시스템이다.
코드·테스트 위치는 [저장소 안내 지도](docs/architecture/repository-map.md), 제품 목적은 [PURPOSE-001](docs/planning/project-purpose.md)을 따른다.

## 제품 흐름

1. **프로젝트와 인터뷰** — 앱 목적과 업무 규칙을 설명하면 문서 모델이 질문하고 요구사항 초안을 작성한다.
2. **명세 편집·승인** — 정상·예외·권한 시나리오와 기대 결과를 검토·승인하며, 승인 버전이 코드 생성의 기준이 된다.
3. **코드 생성·격리 실행** — 코드 모델이 Python 3.12 또는 Node.js 22 표준 라이브러리로 앱·테스트·안내서를 생성하고, 호스트 작업자가 네트워크가 차단된 Docker 컨테이너에서 실행·검증한다.
4. **독립 검사·자동 수정** — 승인 시나리오 기준으로 HTTP·Chromium 독립 검사를 수행하고, 결함 시 동일 조건 재검사를 포함해 최대 3회 자동 수정한다(불완전 관측은 보류).
5. **미리보기·제보·납품** — 임시 미리보기에서 앱을 직접 조작·제보하고, 최종 확인 후 앱·안내서·검사 기록을 ZIP으로 수령한다.

## 빠른 시작과 운영 문서

- **개발 실행 · 테스트**: Linux Docker 호스트에서 `bash scripts/runtime/session/start-development.sh`로 앱과 작업자를 함께 시작한다. 상세 명령·검증 러너는 [실행·테스트 운영](docs/operations/runtime-and-testing.md)을 따른다.
- **로컬 모델 · DGX**: 기본 역할 모델은 문서 `Qwen3.6-35B-A3B`, 코드·검증 `Qwen3-Coder-30B-A3B`, 임베딩 `nomic-embed-text`이며 역할별 설정으로 교체 가능하다. 상세는 [모델·DGX 운영](docs/operations/models-and-dgx.md)을 따른다.
- **팀 Git · 8080 배포**: `codex/*` 브랜치 → 필수 CI 통과 → squash 자동 병합을 따른다. 상세는 [팀 Git·배포 운영](docs/operations/git-and-deploy.md)을 따른다.

## 확인된 범위와 남은 작업

- **구현 범위**: 5화면 흐름, PostgreSQL 영속성, Python/Node 격리 실행, 독립 HTTP·Chromium QA(`QA_NEXT_ACTIVE=1`), 자동 수정(최대 3회), 미리보기 제보, 최종 확인·ZIP 납품이 구현되어 있다.
- **현재 한계**: 생성 HTTP 앱은 메모리 저장 기반이며, 브라우저 앱은 `localStorage`를 지원한다. 외부 API·기기 연동과 공식 문서 검색(RAG) 기본 도입은 [제품 로드맵](docs/planning/next-week-roadmap.md)에 따라 후속 범위다.
- **운영 버전**: `main` 병합과 Spark 8080 배포는 별개이며 `/status`, `/revision.txt`, `/api/status`로 일치 여부를 확인한다.

## 에이전트 진입점과 결정 기준

- 저장소 작업 지침·가드레일: [AGENTS.md](AGENTS.md)
- 핵심 설계 결정 (`CORE-001~007`): [core-decisions.md](docs/planning/core-decisions.md)
- 초기 인터뷰 결정 (`DEV-001`): [interview-decisions.md](docs/planning/interview-decisions.md)
- 단계별 평가 기준 (`EVAL-001`): [staged-app-evaluation.md](docs/planning/staged-app-evaluation.md)
