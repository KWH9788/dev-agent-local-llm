# 트랙 A 정적 앱 생성 파일 소유권

## 적용 결정

CORE-001·002를 적용해 생성 요청의 파일 소유권과 검사한 리비전을 인계한다. CORE-003의 근거는 실제 파일 판정 결과다. CORE-004의 승인본과 CORE-005의 지정 모델은 그대로 사용한다.

## 변경 내용

- 공통 원인. 기존 요청의 Python 응답 예시와 필수 파일 설명은 `app.py`를 요구한다. 뒤의 정적 호스트 설명은 정적 앱에서 같은 파일을 제외하라는 상충 지시를 준다.
- 공통 해결. 실행 유형과 런타임 조합마다 생성 파일과 시스템 파일을 명시한다. 구조화 출력 스키마와 생성 후 검증은 기존 계약을 유지한다.
- 책임과 정보 경계. 파일 계약은 생성기가 제공한다. 사용자의 승인본과 별개인 실행 형식이며 평가 앱의 정답이나 외부 API 값을 모델에 추가하지 않는다.
- 독립 판별. 외부 연동이 없는 브라우저 메모리 앱과 API 문서 컨텍스트를 사용한 생성 호출에서 같은 파일 계약을 받는지 확인한다. 정적 인터페이스의 정상 응답에는 공통 호스트가 붙고 중복 `app.py`가 있는 응답은 거부돼야 한다. 기존 HTTP 및 브라우저 자산 검사도 실행한다.

## 검증 결과

- 변경 전 Docker에서 `AssetTests.test_generation_declares_static_host_ownership_and_rejects_duplicate`를 실행했다. 일반 생성과 공식 문서 컨텍스트가 있는 생성 모두 파일 계약 확인에서 실패했다(종료 1).
- 변경 후 Docker Compose와 PostgreSQL에서 `python -m unittest -v tests.unit.test_generation tests.unit.test_ui_assets` 30건이 통과했다(종료 0). 두 호출에서 정적 응답에 공통 호스트가 추가되고 중복 `app.py` 응답이 `invalid_generated_files`로 거부됐다. 최초 단독 컨테이너 실행에서 DB 환경 변수 누락으로 끝난 13건도 Compose 재실행에서 통과했다.
- `COMPOSE_PROJECT_NAME=foundation-test-file-ownership HTTP_PORT=18270 bash scripts/tests/test-foundation.sh`는 헬스 검사 6건과 DB 장애·복구·컨테이너 재생성 후 데이터 보존을 통과했다(종료 0). 결정 문서와 공백 검사도 통과했다.

## 미완료 및 열린 질문

트랙 A의 생성 프롬프트와 모형 응답 검사 결과를 인계한다. 트랙 B는 이 변경이 포함된 병합 리비전에서 검색 유무별 첫 요청·원본 응답·파일 판정·격리 기동 결과를 보존한다. DGX 예약과 지정 모델 실제 생성은 이번 검사에서 수행하지 않았다. 8080 운영 반영은 별도 작업이다. [트랙 B 재검증 계획](https://github.com/KWH9788/dev-agent-local-llm/blob/e8538adf7256a56ba0ed07a0bdce4e2c8af7e843/docs/planning/track-b.md#생성-파일-거부-장애-대응-계획-2026-12-03)
