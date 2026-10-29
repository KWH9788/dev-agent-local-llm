# 협업자 보호 규칙 조회

상태: 미완료 실험. PR #15의 실제 읽기 전용 토큰 조회가 권한 오류로 실패해 자동 병합을 해제하고 초안으로 보존했다. 이 변경을 해결책으로 배포하지 않는다.

## 적용 결정

- TEAM-002~005: Write 계정의 PR 게시·보호 확인·자동 병합과 안전한 브랜치 정리를 유지한다.
- CORE-001~007: 제품 기능 변경이 아니므로 요구사항 변경이나 기능 준수를 주장하지 않는다. CORE-004·006의 고객 승인·납품 승인과 저장소 병합을 구분한다.

## 변경 내용

- 관리자 읽기 권한이 필요한 REST 보호 조회를 main ref의 GraphQL 보호 규칙 조회로 대체하는 안을 시험했다. 소유자 인증에서는 성공했지만 contents-read CI 토큰에서는 실패했다.
- 별도 검사 스크립트에서 관리자 보호, strict 검사, PR 필수, 강제 푸시·삭제 금지, 필수 검사 5개와 제공 앱 ID 15368을 검증한다. GraphQL 오류와 누락된 응답도 차단한다.
- 모의 Write 계정은 REST 조회를 거부한다. 정상 Publish와 조회 실패 시 병합 차단, 보호 항목 누락·약화와 검사 제공자 오류를 검사한다.
- 기존 필수 decision-structure CI에 contents-read 토큰으로 실서버 보호 조회를 추가한다. 기본 토큰 외 비밀값이나 새로운 관리자 자동화는 사용하지 않는다.

## 검증 결과

- 소유자 계정 GraphQL 조회: 실제 main 보호 조건과 필수 검사 5개 확인.
- PR #14: 필수 검사 5개 성공 확인 후 정상 squash 병합, 병합 커밋 145629a5261499635cf0cdc5ab7956b87fe257a4.
- `scripts/test-team-workflow.ps1`: 샌드박스 임시 Git config 쓰기 권한 오류 후 사용자 승인으로 제한 밖에서 재실행, 전체 통과(종료 코드 0). 기존 REST 스크립트로 되돌렸을 때 모의 Write 계정 오류로 실패하는 것도 재현하고 수정본을 복원했다.
- `scripts/check-main-protection.ps1 -Repository KWH9788/dev-agent-local-llm`: Windows PowerShell 5.1에서 실서버 보호 확인 통과(종료 코드 0). GraphQL의 ref 문자열도 변수로 전달해 Windows 인자 인용 문제를 피했다.
- `scripts/check-decisions.ps1`, `git diff --check`: 통과(종료 코드 0). 문서 검사는 제품 동작을 증명하지 않는다.

## 미완료 및 열린 질문

- CI 실행 40839728982의 decision-structure 작업 123332911602에서 모의 테스트는 성공했지만 실서버 조회는 `Resource not accessible by integration`으로 실패했다. contents-read 토큰만으로 해결할 수 있다는 가정은 성립하지 않았다. 필수 검사를 제거하거나 실패를 무시하지 않았다.
- 보호 조회 전용 GitHub App의 Administration: read 권한을 사용하는 대안은 사용자 승인과 실제 설치·검증이 필요하다. 자동 병합은 비활성화했다.
- 팀원 개인 인증으로의 실행은 직접 확인하지 않았다. 최신 main 반영 후 본인 계정에서 검사 가능하다.
- PR #14의 실제 Qwen3-Coder 실행·생성 앱 검증 미완료 상태는 이번 Git 운영 수정으로 해소되지 않는다.
