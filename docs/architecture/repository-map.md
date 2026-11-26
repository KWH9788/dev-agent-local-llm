# 저장소 안내 지도

파일을 찾을 때는 먼저 아래 기능을 고른다. 백엔드의 `service.py`는 해당 기능의 API·저장·상태 처리이며, 모델 지시와 검사 형식은 같은 기능 폴더의 별도 파일에 있다.

## 기능에서 코드 찾기

| 찾는 기능 | 백엔드 (`backend/src/dev_agent/`) | 화면 (`frontend/src/`) | 주요 검사 (`backend/tests/unit/`) |
| --- | --- | --- | --- |
| 프로젝트·인터뷰 | `features/conversation/` | `main.jsx`의 프로젝트·인터뷰 화면 | `test_interview.py` |
| 요구사항 편집·승인 | `features/requirements/`, `workflows/approval.py` | `features/requirements/` | `test_requirements.py`, `test_approval.py` |
| 코드 생성·정적 자산 | `features/generation/` | `features/generation/` | `test_generation.py`, `test_ui_assets.py` |
| 빌드·실행·실패 수정 | `features/execution/` | `features/execution/` | `test_execution.py`, `test_day1.py` |
| 독립 HTTP·브라우저 검사 | `features/verification/` | `features/verification/` | `test_verification.py`, `test_browser*.py` |
| 미리보기·결함 요청·납품 | `features/delivery/` | `features/delivery/` | `test_delivery.py` |
| 모델 연결·준비·전환 | `models/` | `features/models/` | `test_model_runtime.py` |
| 상태 확인·API 조립 | `main.py` | `features/dashboard/` | `test_health.py` |
| 공통 산출물 형식·통신 | `shared/artifacts.py` | `shared/` | 각 기능 검사에서 확인 |

`main.py`와 `main.jsx`는 앱 진입점이다. 이번 정리는 파일 위치와 참조를 바꾸며 기존 함수 책임까지 분해하지 않는다. 기능 폴더 사이의 의존성은 기존과 같고 새 기능은 가장 가까운 기능 폴더에 추가한다.

## 실행·검사 도구 찾기

- `scripts/runtime/`: 개발 세션 시작, 실행/검증/미리보기 작업자, 생성 앱의 제한 컨테이너 실행과 관측 도구. 시작 명령은 저장소 루트에서 `bash scripts/runtime/start-development.sh`.
- `scripts/models/`: 모델 서비스 설치, 모델·캐시·클러스터 진단. 임의 모델 전환 전에 공용 DGX 사용 상태를 확인한다.
- `scripts/tests/`: `test-foundation.sh`, `test-interview.sh`, `test-code-runner.sh`, `test-model-lifecycle.sh`와 서비스 관측 도구. 테스트 전용 Compose 프로젝트와 DB를 사용한다.
- `scripts/*.ps1`: 팀 Git·PR·보호 설정·문서 검사. 저장소 작업 지침에서 직접 호출하는 기존 진입 경로를 유지한다.
- `backend/tests/unit/`: 단위·DB 경계 검사. `fixtures/`는 합성 앱과 공통 입력, `probes/`는 실행 중 API·저장·브라우저 검사 도구다. `unit` 일부에는 PostgreSQL이 필요하므로 Docker에서 실행한다.
- `frontend/tests/`: 공통 함수와 화면 구성 요소 검사. Docker 프런트엔드 빌드에서 실행한다.
- `tests/e2e/`: `session/` 개발 세션, `models/` 모델 준비·복구, `verification/` 브라우저 판별·평가 진단, `delivery/` 미리보기·납품 연결 검사. 실제 모델 진단은 자동 실행 테스트와 구분한다.

## 문서·설정·실행 데이터 찾기

- [README](../../README.md): 프로젝트 소개·현재 지원 범위·주요 실행 방법.
- [계획](../planning/): 목적·핵심 결정·인터뷰 결정·로드맵·평가 계획. 기존 결정 문서 위치를 유지한다.
- [운영](../operations/): 기능별 실행·진단·배포 절차.
- [구현 기록](../implementation/records/): 월별(`YYYY-MM`) 구현 기록. [템플릿](../implementation/TEMPLATE.md)으로 새 기록을 같은 월에 추가한다.
- `docs/implementation/evidence/`: 과거 실제 실행 증거. 기록과 함께 보존하며 모델 입력으로 사용하지 않는다.
- [에이전트 지침](../agent-guidelines/): 팀 공통 구현·검증 원칙. 각 영역의 `AGENTS.md`와 함께 적용한다.
- `infra/`: Compose, 고정 브라우저 이미지, 모델 관리자 설정. `.env.example`은 비밀값 없는 설정 안내다.
- `workspace/`, `data/`, `evals/`: 실행 산출물·검색 데이터·평가 자료의 예약 위치. Git 무시 규칙과 증거/모델 입력 경계를 유지한다.

## 삭제 기준

이번에 삭제한 것은 새 기능 구조로 대체된 빈 디렉터리 표시(`.gitkeep`)뿐이다. 사용 빈도가 낮다는 이유만으로 수동 진단 도구나 과거 평가 기록을 삭제하지 않는다. 실행 데이터·모델 가중치·비밀값은 정리 대상으로 다루지 않는다.
