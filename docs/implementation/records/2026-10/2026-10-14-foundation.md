# Spark 상시 운영 기반

## 적용 결정

- CORE-005: 외부 AI 호출·비지정 모델 대체가 없다. 모델 상태를 미연결로 표시한다.
- CORE-001·002·004: 후속 문서 버전·승인 기능의 저장 기반만 준비한다. 해당 기능 준수를 주장하지 않는다.
- CORE-003·006·007: 생성 코드 검증·납품·반복 수정은 이번 범위에 없다.

## 변경 내용

FastAPI·React/nginx·PostgreSQL을 Compose로 구성했다. DB 영속 볼륨, 상태 검사, 재시작 정책,
로그 제한, 환경별 주소를 추가했다. DB/API는 호스트 포트를 공개하지 않는다.
의존성과 이미지 digest를 고정하고 통합 검사를 CI 최종 판정에 연결했다.
24시간 관찰은 성공·실패·관찰 공백을 기록한다. docs/operations/foundation.md를 참조한다.

## 검증 결과

- Spark ARM64, Docker 29.6.2, Compose 5.2.0 확인.
- npm 잠금 파일 생성 종료 코드 0, audit 0 vulnerabilities.
- bash scripts/tests/test-foundation.sh: Spark 종료 코드 0. 실제 DB 연결, DB 장애 503 및 복구,
  liveness 유지, HTTP 프록시, 컨테이너 재생성 후 데이터 보존 통과.
- 관찰 스크립트 정상 연결 passed/연결 차단 failed 판정도 포함한 재검사 종료 코드 0.
- 원격 증거: /tmp/dev-agent-foundation-20261014/foundation-test-final.log.
- GitHub 보호 설정 재조회: 기존 세 검사 유지, foundation-runtime 추가 확인.
- Windows PC와 내장 브라우저에서 HTTP 접근 시간 초과. Spark 내부 HTTP는 정상이다.
- CI·운영 배포·24시간 관찰은 이후 PR 및 원격 실행 증거로 확인한다.

## 미완료 및 열린 질문

- 지정 모델 배포·분산 추론 미검증. 기존 Ollama의 qwen2.5-coder:7b는 사용하지 않았다.
- 인터뷰·문서 버전·승인, 백업·복원, 생성 코드 격리 실행은 후속 구현이다.
- 호스트 재부팅과 24시간 관찰은 실제 결과 확인 전까지 미검증이다.
