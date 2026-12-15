# 로컬 LLM 자동 개발 시스템

파일 위치는 [저장소 안내 지도](docs/architecture/repository-map.md)에서 기능별로 찾을 수 있습니다.

첫 목표는 WebTestPilot과 원본 벤치마크를 활용해 로컬 QA 모델의 결함 탐지 성능과 자원 효율성을 비교하는 KCI 논문 초안입니다. [연구 원칙](docs/planning/research-principles.md)에 따라 원본 재현과 채점 검증부터 진행합니다. 실험 결과와 추천 모델은 아직 확정되지 않았습니다.

제품에서는 연구자 한 명이 요구사항 분석·코드 생성·디버깅 에이전트로 웹앱을 만들고 실행 결과를 확인합니다. [프로젝트 목적과 다섯 화면](docs/planning/project-purpose.md)

## 현재 제품 흐름

1. **프로젝트와 인터뷰.** 새 프로젝트에서 앱의 목적과 업무 규칙을 설명하거나 기존 대화를 이어갑니다. 문서 모델이 필요한 내용을 질문하고 요구사항 초안을 작성합니다. [인터뷰 운영](docs/operations/interview.md)
2. **명세 편집·승인.** 사용자가 정상·예외·권한 시나리오와 기대 결과를 확인해 승인합니다. 편집은 새 버전으로 기록하며 이후 대화의 미반영 여부를 확인할 수 있습니다. 승인한 문서와 버전이 코드 생성의 기준이 됩니다. [요구사항 운영](docs/operations/requirements.md)
3. **코드 생성·격리 실행.** 지정 코드 모델이 지원 범위에서 Python 3.12 또는 Node.js 22 표준 라이브러리 런타임과 앱 유형을 선택합니다. 앱·생성 테스트·안내서를 저장하고, UI 앱에는 HTML·CSS·JS 자산을 포함합니다. 실행을 예약하면 호스트 작업자가 Docker에서 빌드·기동·생성 테스트를 실행하고 로그를 남깁니다. [코드 생성과 실행](docs/operations/code-generation.md)
4. **독립 검사·수정.** 승인 시나리오와 인터페이스 정보를 바탕으로 HTTP 또는 제한된 Chromium 검사를 생성합니다. 실제 응답·화면 상태를 승인 기대값과 비교해 결함과 관측 증거를 기록합니다. 유효한 계획을 고정해 수정본을 재검사하며 동일 승인 문서·시나리오의 자동 수정은 최대 3회입니다. 검사 계획이나 관측이 불완전하면 보류합니다. [독립 검증 운영](docs/operations/verification.md)
5. **미리보기·제보·수령.** 임시 미리보기에서 앱을 조작하고 승인 범위의 결함이나 요구사항 변경을 제보할 수 있습니다. 앱 결함은 증거를 확인해 수정·재검사하고 요구 변경은 문서 편집·재승인으로 연결합니다. 현재 버전의 독립 검사와 시나리오별 직접 확인 및 최종 승인 후 앱·실행 안내·검사 기록을 ZIP으로 받습니다. [미리보기와 결과물](docs/operations/delivery.md)

## 구성과 실행 환경

- **React·FastAPI·PostgreSQL.** 화면에서 각 단계를 진행하고 API가 상태·버전·예약·판정을 처리합니다. PostgreSQL에는 대화·명세·승인·생성본·실행 로그와 확인 이력을 보관합니다. LangGraph는 승인 흐름에 사용합니다. [저장소 안내 지도](docs/architecture/repository-map.md)
- **Docker Compose와 호스트 작업자.** Linux Docker 호스트에서 `bash scripts/runtime/start-development.sh`로 앱과 실행·검증·미리보기 작업자를 시작합니다. Ctrl+C는 작업자를 종료하며 앱과 DB는 보존합니다. 생성 앱은 네트워크를 차단한 제한 컨테이너에서 실행됩니다. [서비스 운영](docs/operations/foundation.md)
- **지정 로컬 모델.** 문서는 Qwen3.6-35B-A3B, 코드 생성·검증은 Qwen3-Coder-30B-A3B-Instruct입니다. 두 DGX에서 지정 문서 모델의 BF16 분산 추론과 지정 코드 모델의 생성 및 일부 결함 수정 사례를 확인했습니다. 호스트 모델 관리기가 설정된 환경에서는 작업별 모델 준비를 자동화합니다. 지정 임베딩 모델은 nomic-embed-text입니다. 공식 문서 검색(RAG)의 추가 개발과 기본 흐름 도입은 [연구 로드맵](docs/planning/next-week-roadmap.md)에 따라 보류합니다. [모델 서버](docs/operations/model-serving.md) · [모델 자동 준비](docs/operations/model-lifecycle.md)

## 확인된 범위와 남은 작업

- **소스와 실행 증거.** 기본 UI 상호작용·상태 관측과 독립 HTTP 검사, 자동 수정·재검사, 미리보기 제보·수정본 확인, 최종 확인·ZIP 경로가 구현돼 있습니다. Docker·Chromium 회귀에서 실제 앱을 실행했고 일부 모델 응답은 고정 모형을 사용했습니다. 실제 DGX 모델에서는 HTTP 결함 검출·수정 성공과 별도로 101자 경계 조건 누락, 브라우저 조건 오판·검사 보류도 확인했습니다. [실기와 남은 제약](docs/planning/track-a.md#진행-현황) · [미리보기 제보 구현 기록](docs/implementation/records/2026-11/2026-11-19-preview-defect-requests.md)
- **현재 지원 한계.** HTTP 앱은 서버 메모리를 사용합니다. 브라우저 앱의 `localStorage`는 현재 미리보기의 새로고침과 격리 검사에서 사용할 수 있습니다. 외부 서비스·기기 연동과 공식 문서 수집·검색을 이용한 생성은 후속입니다. 지정 모델이 복합 자연어 조건을 빠짐없이 검사로 옮기는 능력에도 한계가 있습니다. [미리보기 저장 범위](docs/operations/delivery.md#임시-미리보기) · [검증 지원 한계](docs/operations/verification.md#지원-한계)
- **운영 버전.** `main`의 코드와 8080에 배포된 화면·API의 버전은 각자 확인합니다. `/status`에서 화면·API 버전과 API·DB·문서 모델의 상태를 봅니다. 2026-11-26 운영 조회에서 `/revision.txt`와 `/api/status`는 모두 `cf3ea9a`였고, API·DB는 정상이며 문서 모델은 `unavailable`을 반환했습니다. 별도 역할 조회에서는 코드 모델이 활성 역할이며 준비된 상태로 표시됐습니다. 배포·DB 보존 확인은 운영 절차를 따릅니다. [8080 운영 반영](docs/operations/spark-github.md#8080-운영-반영과-완료-보고)

## 개발 로드맵

개발 순서와 단계별 확인 기준은 [연구 로드맵](docs/planning/next-week-roadmap.md)을 따릅니다.

## 인터뷰 결정사항

구현 작업은 [AGENTS.md](AGENTS.md)를 진입점으로 시작합니다. [핵심 설계 결정](docs/planning/core-decisions.md)에 문서 기반 에이전트 협업 원칙, 변경 권한, 구현 시 확인할 검사 기준을 기록합니다. 핵심 원칙 변경은 사용자 확인이 필요하며 세부 구현은 자율적으로 선택합니다.

문서 구조 검사: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-decisions.ps1`. 이 검사는 제품 동작 준수를 증명하지 않습니다.

아래 항목은 로컬 LLM 시스템에 구현할 요구사항이며, 이 저장소를 개발하는 Codex의 행동 지침이 아닙니다. 고객 앱별 요구사항은 해당 프로젝트에서 관리합니다. 시스템은 특정 업종 대신 인터뷰·승인·구현·검증·납품 흐름과 통제 기능을 기준으로 검증합니다.

연구자가 요구사항 승인과 실행 가능한 앱의 최종 확인을 담당합니다.

상세 기준과 남은 확인 사항은 [인터뷰 결정 기록](docs/planning/interview-decisions.md)을 참고하세요.

## 팀 협업

주로 Codex를 사용하는 2인 팀은 [AGENTS.md](AGENTS.md)와 [팀 Git 운영](docs/operations/spark-github.md)을 따른다. 작업마다 브랜치를 생성하고 PR 필수 검사 통과 후 사람 리뷰 승인 없이 자동 병합하며, 병합을 확인한 브랜치만 정리한다. 제품 요구사항·납품 승인은 별도로 유지한다.
