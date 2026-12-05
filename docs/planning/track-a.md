# 앱 생성·검증 실행 기록

**마지막으로 확인한 결과 (2026-12-05)** · 지정 모델 생성 앱의 미리보기에서 세계은행 조회 HTTP 200과 실제 관측값·출처를 확인했다. 별도 모형 Chromium 관측은 **4/5**였다. 제품의 자동 계획은 최종 재검사에서 `invalid_json_response`로 보류됐다. [외부 API 통합 실기](../implementation/records/2026-12/2026-12-05-track-a-day5-public-api-evaluation.md) · [이전 자동 수정 증거](../implementation/records/2026-12/2026-12-05-track-a-repair-regressions.md)

## 진행 현황

2026-11-26 소스 기준으로 미리보기 결함 접수·수정본 재확인(PR #48)과 불완전한 브라우저 관측의 수정 보류(PR #47)가 병합됐다. 실제 Docker·Chromium 회귀와 모형 응답으로 흐름을 확인했으며, 지정 모델의 승인 조건 누락·오판과 운영 배포 확인은 별도 증거가 필요하다. 현재 지원 한계는 [README](../../README.md#확인된-범위와-남은-작업)에 있고, 11-18 실기 증거와 그 후속 기록은 아래에 남긴다.

- 1일차: PR #38·253a71b에서 승인 절차 추적·내용 검토·실행 실패 자동 수정을 구현하고 CI6개·8080 확인을 마쳤다. [1일차 기록](../implementation/records/2026-11/2026-11-17-week2-day1.md)을 따른다.
- 2일차: HTML·CSS·JS 자산·공통 정적 호스트·미리보기 전달과 개발 브라우저 회귀를 구현했다. 실제 모델 설정 패널은 제한 Docker 실행과 브라우저8개 관측을 통과했고 카운터의 실제 모델 테스트는 보류로 남았다. [2일차 기록과 증거](../implementation/records/2026-11/2026-11-18-week2-day2.md)를 참고한다. 최종 필수 검사·배포 상태는 해당 변경 PR과 배포 보고를 확인한다.
- 3일차 진행: 승인본 기반 UI 계획·별도 내용 검토·격리 Chromium 관측을 결함/수정·미리보기·ZIP에 연결했다. Docker 단위134개와 실제 Python/Node 정상·결함 판별11개를 확인했다. 실제 모델 테스트는 정상/공개 권한의 관측 성공과 예외 대상 오류·계획 의미 누락·보류가 남아 전체 완료로 판정하지 않는다. 대상 연결 실패는 코드 결함과 구분해 증거를 보존하고 보류한다. [3일차 기록과 실제 모델 테스트 요약](../implementation/records/2026-11/2026-11-18-week2-day3.md)을 따르며 필수 CI·8080 상태는 PR #40과 배포 보고에서 구분한다.

3일차 계속(같은 날): 승인 절차/기대 문구 구획·검토 순번, 형식6 초기 버튼 연결, 기술적 대상 모순 및 선언된 지속 관측의 구간 누락 검증을 추가했다. Docker 단위140개·Chromium14개 판별을 확인했다. 최종 지정 모델 테스트는 램프의 정상 지속 조건 오분류와 설정 패널 계획 보류가 남아 **3일차 진행 중**이다. [후속 작업 기록](../implementation/records/2026-11/2026-11-18-day3-requirement-alignment.md)과 [모든12건 요약](../implementation/evidence/2026-11-18-day3-alignment-summary.json)을 따른다. 형식·참조 보호를 자연어 의미 완전성으로 해석하지 않는다. 당시 후속 진단은 남은 조건 분해와 범위 인계의 원인을 조사했다.

추가 진단/구현: 집중된 범위 해석·근거 선행 후보는 전 시나리오 판별에서 실패해 제품에 채택하지 않았다. exact text 단언의 중복 문자열 작성만 제거했고 Docker141개·Chromium15개 판별을 확인했다. 실제 램프는 브라우저 통과와 전체 승인 조건 대조가 달랐고 설정 패널은 보류여서3일차 진행 중이다. [후속 진단과 변경](../implementation/records/2026-11/2026-11-18-day3-independent-conditions.md)을 따른다.

후속 원문 대조/배포: 사용자가 허용한 두 합성 검사에서 속성 혼동·관측 시점에 대한 잘못된 설명·접근 조건의 불변 UI 상태 오분류를 확인했다. 이 의미 연결을 독립적으로 판별하는 공통 해법을 추가 조사했다. 참조/구간 검사를 완화하거나 알려진 앱의 정답을 넣어 해결하지 않는다. 단일 text 수정은 PR #42·`cf3ea9a`로 병합·8080 반영했고 실제 화면/API 버전·DB 보존·작업자3개를 확인했다. 추가 변환기 개발 사례도 검사 계획 보류·내부 판별 실패로 남았으며3일차 완료 근거에 포함하지 않는다.

추가 사유3건 대조: 버튼 상태 누락과 중복된 지적1건·비인증 실행 전제를 고려하지 않은 오탐1건·제목 대신 다른 요소의 같은 문자열로도 통과하는 실제 검사 누락1건을 구분했다. 제목 누락은 실제 Chromium 네 비교로 재현했다. 출력 역할/개수와 실행 전제를 추가하는 후보도 고정된 실제 모델 테스트에서 램프 브라우저2건 실패·설정 패널 계획 보류가 남아 제품에서 폐기했다. 조건별 반례 검토 역시 아직 제품에 채택하지 않는다. 업무상 대상과 기술적 관측 대상을 연결하는 문제가 남았다. 역할 존재나 유효 참조만으로 이를 입증했다고 처리하지 않는다. 상세 비교·실패 증거는 위 후속 기록을 따른다.

## 관련 실행 자료

- [2026-12-05-track-a-retained-edit-state](../implementation/records/2026-12/2026-12-05-track-a-retained-edit-state.md)
- [2026-12-04-track-a-operator-recheck](../implementation/records/2026-12/2026-12-04-track-a-operator-recheck.md)
- [2026-12-04-track-a-ordered-repair-evidence](../implementation/records/2026-12/2026-12-04-track-a-ordered-repair-evidence.md)
- [2026-12-02-track-b-first-run-after-track-a](../implementation/records/2026-12/2026-12-02-track-b-first-run-after-track-a.md)
- [2026-12-03-track-a-generation-file-ownership](../implementation/records/2026-12/2026-12-03-track-a-generation-file-ownership.md)
- [2026-12-03-track-a-generation-response-schema](../implementation/records/2026-12/2026-12-03-track-a-generation-response-schema.md)
- [2026-11-19-qa-observation-evidence](../implementation/records/2026-11/2026-11-19-qa-observation-evidence.md)
- [2026-11-19-preview-defect-requests](../implementation/records/2026-11/2026-11-19-preview-defect-requests.md)
- [2026-12-02-track-a-public-api-model-handoff](../implementation/records/2026-12/2026-12-02-track-a-public-api-model-handoff.md)
- [2026-12-02-track-a-public-api-transport](../implementation/records/2026-12/2026-12-02-track-a-public-api-transport.md)
