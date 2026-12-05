# 초기 시스템 실행 증거

2026-11-09 1~3일차의 Docker·DGX 문서 모델·브라우저 검사와 실측 결과는 [구현 작업 기록](../implementation/records/2026-11/2026-11-09-roadmap-days-1-3.md)과 [PR #17](https://github.com/KWH9788/dev-agent-local-llm/pull/17)에 연결한다.
지정 코드 모델의 실제 생성과 합성 앱 검사 결과는 [DGX 실제 모델 테스트 기록](../implementation/records/2026-11/2026-11-09-dgx-live-code-verification.md)과 [실제 모델 테스트 PR](https://github.com/KWH9788/dev-agent-local-llm/pulls?q=is%3Apr+head%3Acodex%2Fdgx-live-code-verification)에 남겼다.
4일차의 실제 생성 선행 조건을 확인했다. 생성 앱의 독립 검사에서는 승인된 예외·권한 응답 형식이 충족되지 않았다.

2026-11-11 4일차의 기술 선택·실행 예약·운영자 실행기·격리·브라우저 로그 검증은 [작업 기록](../implementation/records/2026-11/2026-11-11-roadmap-day4-execution.md)과 [작업 PR](https://github.com/KWH9788/dev-agent-local-llm/pulls?q=is%3Apr+head%3Acodex%2Froadmap-day4-execution)에 연결한다.
현재 지원 환경은 Python·Node 표준 라이브러리다. 실제 생성본의 빌드·기동·생성 테스트는 통과했으며, 독립 API 검사에서 발견한 오류 응답 본문의 불일치는 5일차 검증·수정 흐름으로 이어갈 항목이다.

2026-11-11 5일차의 승인 시나리오 기반 HTTP 검사·결함·수정·재검증·3회 제한은 [작업 기록](../implementation/records/2026-11/2026-11-11-roadmap-day5-verification.md)과 [PR #20](https://github.com/KWH9788/dev-agent-local-llm/pull/20)에 남겼다.
실제 컨테이너와 모형 모델에서 Python·Node의 실패·수정·같은 검사 재실행을 확인했다. 지정 모델의 실제 결함 검출과 앱 수정도 실행했고 수정본은 원래 독립 API 검사를 통과했다. 다만 지정 검증 모델이 승인된 101자 요청을 정확하게 계획하지 못해 최신 실제 모델 테스트는 보류했다. 불완전한 계획의 현재 통과 처리를 차단했으며, 5일차 전체 완료로 판정하지 않는다.

2026-11-17 6일차 기능과 7일차의 Docker 전체 연결·차단·재기동·CI 검사를 [PR #36](https://github.com/KWH9788/dev-agent-local-llm/pull/36)에서 확인했다. 실제 모델의 다중 조건 누락과 생성 테스트 실패 수정 연결은 미완료로 기록했다.

## 관련 실행 자료

- [2026-11-17-days6-7-delivery](../implementation/records/2026-11/2026-11-17-days6-7-delivery.md)
- [2026-10-15-dgx-model-serving](../implementation/records/2026-10/2026-10-15-dgx-model-serving.md)

- [2026-11-11-approved-http-checks](../implementation/records/2026-11/2026-11-11-approved-http-checks.md)
