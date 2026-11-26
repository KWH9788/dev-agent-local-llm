# 제한된 소스 디렉터리의 이미지 소유자 수정

## 적용 결정

CORE-005의 로컬 운영 기반 수정이며 추론 모델·경로는 변경하지 않는다.
CORE-001~004·006·007 제품 기능 범위는 변경하지 않는다.

## 변경 내용

Spark 소스 디렉터리는 모드 700이었다. COPY가 root 소유로 복사하여 UID 10001의 API가
dev_agent.main을 import하지 못했다. 사용자 승인에 따라 이미지 내부 src와 tests의 소유자를
실행 사용자로 지정한다. 호스트 파일 권한은 변경하지 않는다.
CI는 모드 700인 소스 디렉터리에서 빌드하여 같은 결함을 검사한다.

## 검증 결과

수정 전 실제 배포에서 ModuleNotFoundError 및 unhealthy 재현.
이미지 내부 /app/src/dev_agent는 root 소유 700임을 확인했다.
수정 후 Spark 임시 복사본에서 소스·테스트 디렉터리를 700으로 설정하고
`HTTP_PORT=18081 bash scripts/tests/test-foundation.sh` 실행: 종료 코드 0.
실제 DB 연결, 장애·복구, 저장 보존, 관찰 성공·실패 판정 통과.
증거: `/tmp/dev-agent-foundation-20261014/ownership-test.log`.
문서 구조 검사와 `git diff --check`도 종료 코드 0.
기존 기반 PR #6은 필수 검사 4개 통과 후 병합되었다.
승인된 SSH 터널로 브라우저에서 정상·DB 장애·복구 표시를 확인했다.
API 프로세스 종료 후 RestartCount=1 및 HTTP 정상 응답도 확인했다.

## 미완료 및 열린 질문

운영 배포 재검증·실제 재부팅·24시간 관찰 완료가 남아 있다.
