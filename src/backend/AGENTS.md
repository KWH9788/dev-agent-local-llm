# Backend 작업 지침

## Module Context

에이전트 산출물과 실행 상태를 API·저장소·검증 실행에 연결하는 영역이다.

## Tech Stack & Constraints

FastAPI·PostgreSQL과 LangGraph 승인 워크플로를 사용한다. Python 의존성 버전은 requirements.lock에 고정한다. LangChain 기반 검색과 ChromaDB는 후속 구현이다.

개발 실행·빌드·테스트는 [루트 Docker 개발 환경 지침](../../AGENTS.md#docker-개발-환경)에 따라 구성한다. Python 의존성은 컨테이너에서 재현 가능하게 설치하고, DB·모델 서버 주소는 설정으로 주입한다.

## Implementation Patterns

- 인계 문서 검증을 워크플로 전이 전에 수행하도록 설계한다. 프롬프트에만 형식 검사를 맡기지 않는다.
- 문서 ID·버전·요구사항 참조를 API와 저장 계층 사이에서 유지한다.
- 모델 응답, 실제 명령 실행 결과, 사람의 승인 기록을 구분한다.
- 보일러플레이트·네이밍 관례는 아직 없다. 최초 구현에서 정하고 이후 재사용한다.

## Testing Strategy

최소 서비스 검사는 루트에서 `bash tests/runners/test-foundation.sh`를 실행한다. Python unittest와 PostgreSQL을 컨테이너에서 사용한다. 버전·명령은 [운영 문서](../../docs/operations/foundation.md)를 따른다.
인터뷰 검사는 `bash tests/runners/test-interview.sh`로 실행한다. 모형 HTTP 모델·실제 PostgreSQL·nginx·재생성을 포함하며 실제 DGX 추론과 구분한다. [인터뷰 운영](../../docs/operations/interview.md)을 따른다.
요구사항 문서의 형식·편집·버전·원본 연결·승인·재승인·현재 승인본 조회 거부·실패·복구·잠금과 HTTP·재생성 보존도 같은 인터뷰 검사에서 실행한다. [초안 운영](../../docs/operations/requirements.md)을 따른다.
같은 인터뷰 검사에서 실행 예약·중복 작업·승인 재검사·실행기 만료·실제 Python/Node 격리 컨테이너와 실행 로그 보존을 검사한다. 실행기는 단일 개발 세션에서 앱과 함께 시작하며 API 컨테이너와 생성 앱에 Docker 접근 권한을 전달하지 않는다.
독립 검증·결함 보고·고정 검사 재실행·동일 시나리오 3회 수정 제한·이전 결과 거부도 같은 검사와 필수 CI에서 확인한다. [검증 운영](../../docs/operations/verification.md)을 따른다.
UI 생성본은 버전6(기존5 호환)의 제한된 브라우저 계획을 사용한다. 승인본 기반 검사/내용 검토와 앱 소스의 정보 경계를 유지하고 실제 Chromium·화면 증거·권한 직접 요청·고정 계획 수정/재검사·ZIP·재기동 보존을 같은 필수 CI로 검사한다. 메모리 UI와 저장/외부 연동 지원을 구분한다.
문서 검증·상태 전이는 단위 테스트, 저장·재조회는 통합 테스트로 확인한다. 잘못된 승인 버전, 누락된 참조, 재검증 실패, 재시도 한계의 경계 조건을 포함한다.

## Local Golden Rules

- 생성 코드 실행 연동에서는 컨테이너와 프로젝트 경로 제한을 함께 확인한다. 폴더 분리를 격리 구현으로 보고하지 않는다.
- 문서 저장 성공과 작업 실행 성공을 구분하고 실패 상태와 증거를 보존한다.
