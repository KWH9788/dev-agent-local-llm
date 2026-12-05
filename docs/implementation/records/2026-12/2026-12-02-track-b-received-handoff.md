# 공식 문서 수신 자료 대조

## 적용 결정

CORE-001·002·004에 따라 원래 승인 문서와 버전에 연결된 검색 결과를 대조한다. EVAL-001에 따라 공개 API 수집과 합성 요구사항 실행을 구분한다.

## 변경 내용

인계 JSON을 만든 뒤 전달 과정에서 출처가 달라지거나 빈 결과가 누락돼도 기존 CLI로는 판별할 수 없었다. 같은 승인본과 수집 당시 캐시를 보존하고 수신 측에서 추출한 참고 자료 전체를 재구성한 JSON과 대조한다. 검증 중 캐시 갱신이나 외부 호출은 없다. 승인은 호출 측이 확인한다.

판별 기준은 JSON 객체 키 순서만 달라지면 성공하고 문서 버전·요구사항 ID·출처 변경 또는 빈 결과 누락은 실패하는 것이다. 다른 분야의 합성 문서로 이 기준을 검사한다. 수신 자료가 어디에서 추출됐는지는 실행 기록에 따로 남긴다.

```sh
python -m dev_agent.features.official_docs --cache original-cache.json verify-handoff approved.json received.json
```

## 검증 결과

- 네트워크 차단 Docker에서 `python -m unittest -v tests.unit.test_official_docs` 6개 통과, 종료 0.
- 2026-12-02 01:21 KST Docker에서 `refresh`로 세계은행 문서 두 건을 새로 수집했다. 합성 승인 문서 demo 버전 2의 SP.POP.TOTL 요청과 memo 요청으로 `handoff`를 실행해 지표 코드 하나와 빈 배열을 각각 확인했다. 출력 파일을 `verify-handoff`로 대조해 `verified_requirements: 2`, 종료 0을 확인했다.

## 미완료 및 열린 질문

이번 수신 파일은 CLI 출력이다. 실제 생성 모델 입력에서의 자료 추출과 검색 유무별 생성 앱의 첫 실행 데이터 비교는 [공통 합류 조건](https://github.com/KWH9788/dev-agent-local-llm/blob/e8538adf7256a56ba0ed07a0bdce4e2c8af7e843/docs/planning/next-week-roadmap.md#남은-작업의-두-흐름-운영)에 따라 진행한다. DGX를 사용하지 않았다.
