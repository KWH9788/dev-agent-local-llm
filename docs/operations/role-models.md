# 역할별 로컬 모델 배정

[CORE-005](../planning/core-decisions.md#core-005--로컬-추론과-역할별-모델-선택)에 따라 배포 담당자가 역할별 모델을 설정한다. 고객 입력으로 주소와 모델을 선택할 수 없다.

| 역할 | 서버가 반환하는 ID | 주소와 허용 IP |
|---|---|---|
| 인터뷰·문서 | DOCUMENT_MODEL_ID | DOCUMENT_MODEL_URL, DOCUMENT_MODEL_ALLOWED_IP |
| 생성·수정 | CODE_MODEL_ID | CODE_MODEL_URL, CODE_MODEL_ALLOWED_IP |
| 검증 계획·검토·요소 선택 | VERIFICATION_MODEL_ID | VERIFICATION_MODEL_URL, VERIFICATION_MODEL_ALLOWED_IP |

.env.example의 ID는 초기 기본값이다. 검증 주소와 IP를 모두 비우면 코드 서버를 공유하고 검증 ID를 요청한다. 코드 ID를 바꿀 때 두 역할이 같은 모델을 사용한다면 두 ID 모두 변경한다. 별도 검증 서버는 직접 준비하며 두 역할용 자동 전환 관리자가 기동하지 않는다. 두 값 중 하나만 설정하거나 허용 IP·모델 응답이 다르면 중단한다. 외부 AI, 프록시, 리디렉션과 오류 시 대체 호출을 허용하지 않는다.

1. 별도 환경에서 모델의 역할별 실제 과제, 누락·오탐, 구조화 출력, 입력 길이, 응답 시간과 메모리를 확인하고 모델 ID와 리비전, 결과를 기록한다.
2. DGX 두 노드에 검증된 가중치를 준비한다. 기본 서빙 예제를 사용할 때 DOCUMENT_MODEL_REVISION 또는 CODE_MODEL_REVISION도 해당 ID와 함께 두 노드에 설정한다. 기존 캐시 확인 도구와 실행 옵션은 기본 모델용이다. 호환성을 별도 확인한다.
3. 모델 관리자 프로세스와 백엔드에 동일한 역할 ID를 주입하고 재시작한다. 사설 주소의 /v1/models와 실제 응답 ID, 역할별 전체 흐름을 확인한다. 실패하면 이전 설정으로 운영자가 복구한다.

임베딩 기본 후보는 향후 해당 기능의 검증에서 결정한다. 이번 변경은 실행 중인 운영 모델을 교체하지 않는다.
