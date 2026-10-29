# 협업자 보호 규칙 조회

## 적용 결정

- TEAM-002~005: Write 계정의 PR 게시·보호 확인·자동 병합과 안전한 브랜치 정리를 유지한다.
- CORE-001~007: 제품 기능 변경이 아니므로 요구사항 변경이나 기능 준수를 주장하지 않는다. CORE-004·006의 고객 승인·납품 승인과 저장소 병합을 구분한다.

## 변경 내용

- 협업자 Publish는 보호 API를 호출하지 않는다. 자신의 HEAD에 대한 main-protection CI 성공과 GitHub Actions 앱 ID를 확인한 뒤 자동 병합을 요청한다. 누락·대기 시 최대 10분, 5초 간격으로 기다린다.
- 전용 GitHub App은 Administration: read와 필수 Metadata: read만 사용하고 이 저장소에만 설치한다. CI에서만 개인키로 수명이 제한된 설치 토큰을 생성한다. 협업자 계정은 Write를 유지한다.
- main-protection job은 관리자 보호, strict 검사, PR 필수, 강제 푸시·삭제 금지, 필수 검사 6개와 제공 앱 ID 15368을 검증한다. 기존 검사 5개에 새 검사를 추가하고 최종 gate에도 연결한다.
- 앱 토큰 Action은 공식 actions/create-github-app-token v2의 fee1f7d63c2ff003460e3d139729b119787bc349 커밋으로 고정한다. 토큰은 현재 저장소에 한정되고 작업 후 폐기된다. App 개인키는 저장소 비밀값으로 보관하며 Git이나 로그에 출력하지 않는다.
- 모의 Write 계정은 보호 API를 거부하지만 체크 결과를 읽어 Publish에 성공한다. 실패·취소·건너뜀·다른 SHA·다른 앱·이전 실행 성공은 자동 병합 근거로 인정하지 않는다.

## 검증 결과

- PR #14: 필수 검사 5개 성공 확인 후 정상 squash 병합, 병합 커밋 145629a5261499635cf0cdc5ab7956b87fe257a4.
- 이전 GraphQL 실험은 소유자 인증에서만 성공하고 contents-read CI 토큰에서는 Resource not accessible by integration으로 실패했다(실행 40839728982). 자동 병합을 해제하고 사용자의 App 방식 승인을 받은 뒤 설계를 변경했다. 조회 실패를 무시하거나 보호 검증을 제거하지 않았다.
- scripts/test-team-workflow.ps1: 사용자 승인으로 제한 밖 임시 Git 저장소에서 App/CI 증거 분리 방식과 이전 커밋·이전 실행·누락 증거 회귀 테스트까지 통과(종료 코드 0).
- 비공개 App KWH9788 Main Protection Reader(ID 5523428, 설치 ID 176472263)를 생성하고 이 저장소 하나에만 Administration: read와 필수 Metadata: read로 설치했다. 개인키를 저장소 비밀값에 등록했고 App ID 변수를 설정했다.
- 실서버 기존 필수 검사 5개를 유지하면서 main-protection을 추가했다. 소유자 인증으로 scripts/check-main-protection.ps1을 재실행해 보호 조건과 검사 6개를 확인했다(종료 코드 0).

## 미완료 및 열린 질문

- 게시 시점에 App 인증 CI와 관리자 권한 없는 토큰의 증거 조회는 PR 검사 대기다. 실제 실행 결과는 PR #15의 main-protection 및 required-checks 로그에서 확인한다.
- 팀원 개인 인증으로 직접 실행하지 않았다. 협업자는 최신 main 반영 후 본인 계정으로 Publish를 사용한다.
- 같은 저장소 브랜치 협업을 대상으로 한다. 외부 fork PR은 비밀값을 받지 못해 검사가 실패할 수 있다.
- PR #14의 실제 Qwen3-Coder 실행·생성 앱 검증 미완료 상태는 이번 Git 운영 수정으로 해소되지 않는다.
