# Infra 작업 지침

## Module Context

보유 장비의 모델 서빙, 저장 서비스, 고객 앱 실행 컨테이너를 구성한다. 관찰 결과와 설계 의도를 구분한다.

## Tech Stack & Constraints

PostgreSQL·ChromaDB 및 모델 서빙을 계획한다. 서빙 도구·이미지·버전은 미확정이며 ollama 폴더명은 도구 고정 조건이 아니다.

## Docker Compose 구성

- [루트 Docker 개발 환경 지침](../AGENTS.md#docker-개발-환경)을 기준으로 공통 서비스와 환경별 차이를 관리한다. Compose 설정은 config/compose에서 관리하고 실행 위치와 설정 파일 경로를 명시한다.
- DB 데이터는 영속 볼륨에 보존한다. 일반 종료와 데이터 초기화 명령을 구분하며, 일상적인 재시작에 데이터 삭제를 포함하지 않는다.
- 여러 clone·worktree를 동시에 실행할 때 Compose 프로젝트 이름과 호스트 포트를 구분해 컨테이너·네트워크·볼륨이 충돌하지 않도록 한다.
- 개발 장비와 DGX의 CPU 아키텍처 및 이미지·의존성 호환성을 확인한다. ARM64·GPU 지원이나 두 장비 분산 추론을 Docker 사용만으로 보장한다고 판단하지 않는다.
- 구성 도입 시 Compose 설정 검사와 실제 서비스 기동·연결·데이터 보존을 확인한다. 확인한 작업환경과 미확인 환경을 구분해 기록한다.

## Implementation Patterns

- 확인한 장비 주소·포트·모델 배포 식별자를 설정으로 분리하고 개인키는 저장소에 넣지 않는다.
- 컨테이너 마운트·권한·네트워크 설정을 명시하고 접근 범위를 검증한다.
- 최소 서비스 구성은 `config/compose/compose.yaml`에 있다. 실행·중지·검증 명령은 [운영 문서](../docs/operations/foundation.md)를 따른다.

## Testing Strategy

최소 서비스 검사는 루트에서 `bash tests/runners/test-foundation.sh`를 실행한다. 장비 동기화는 [운영 절차](../docs/operations/spark-github.md)를 따른다.
구성 도입 시 모델 식별, 장비 간 통신, 추론 요청, 지정 경로 밖 접근 거부를 확인한다. 문법 검사만으로 실행 격리나 분산 추론 성공을 주장하지 않는다.

## Local Golden Rules

- 모델 자동 준비 관리기는 [호스트 운영 도구](../docs/operations/model-lifecycle.md)다. 운영자 계정의 상시 서비스로 실행하며 역할만 받는다. 사용자 서비스의 기존 그룹이 반영되지 않은 환경에서는 승인된 관리자가 전용 시스템 unit을 등록하되 실행 계정과 기존 Docker 그룹을 유지한다. Docker/SSH 권한은 백엔드·생성 앱에 전달하지 않는다. 관리기 자체 모형 검사는 기존 Docker 인터뷰 CI, 실제 두 DGX 전환은 별도 실기 검사로 확인한다.

- 서빙 실패를 외부 AI 자동 대체로 숨기지 않는다.
- 모델 다운로드, 서버 기동, 두 장비 분산 추론을 별도 검증 결과로 기록한다.
