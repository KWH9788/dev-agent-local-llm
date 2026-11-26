# 1주 로드맵과 PowerShell Git 작업 호환성

## 적용 결정

- CORE-001~007: 로드맵의 구현·확인 항목과 완료 조건에 연결했다. 핵심 결정은 변경하지 않는다.
- 이번 변경은 개발 운영 스크립트와 계획 문서다. 고객 앱 기능이나 모델 동작을 새로 구현한 것으로 주장하지 않는다.

## 변경 내용

- 역할 배정 없이 7일의 구현·검증 항목, 선행 조건, 후속 범위를 Markdown으로 저장하고 README에서 연결했다.
- Start의 fetch 후 확인한 최신 main에는 인터뷰·승인·코드 생성 기반과 보호 API 조회 개선(PR #15)이 이미 있었다. 기존 로컬 상태를 기준으로 작성했던 계획을 최신 상태로 보정했다.
- macOS에서 없는 powershell 이름을 고정 호출하던 Publish와 테스트를 현재 PowerShell 실행 파일을 사용하는 방식으로 수정했다. Windows PowerShell 5.1과 PowerShell 7 모두 같은 검사 스크립트를 별도 프로세스로 실행한다.
- CI의 decision-structure에 PowerShell 7 워크플로 테스트를 추가했다. 기존 Windows PowerShell 검사와 보호 확인 절차를 유지한다.
- AGENTS.md와 운영 문서에 pwsh 명령 및 샌드박스 오류 구분을 기록했다. 전역 별칭·보호 우회·인증 변경은 하지 않았다.

## 검증 결과

- macOS PowerShell 7.6.9에서 기존 고정 호출을 실행: powershell 명령을 찾지 못해 종료 코드 1.
- 동일 환경에서 현재 PowerShell 실행 파일로 check-decisions.ps1 실행: PASS, 종료 코드 0.
- Start의 최초 실행은 .git/FETCH_HEAD 쓰기 제한으로 실패했다. 사용자 요청 범위에서 같은 스크립트를 승인된 권한으로 실행했고 최신 main 기반 작업 브랜치 생성은 종료 코드 0.
- 샌드박스 안의 gh auth status는 실패했으나 승인된 실행 환경에서는 동일 계정 인증이 정상, 종료 코드 0이었다. 토큰을 변경하지 않았다.
- `pwsh -NoProfile -File scripts/test-team-workflow.ps1`: 승인 환경에서 전체 PASS, 종료 코드 0. Start·Publish 생성/갱신·보호 검사 실패 차단·미병합 정리 거부·병합 후 정리·문서 및 공백 실패 감지를 확인했다. 최초 샌드박스 실행은 복제 지연 후 중단(143)했으며 통과로 계산하지 않았다.
- `pwsh -NoProfile -File scripts/check-decisions.ps1`, `git diff --check`, 변경 Markdown의 상대 링크 존재 검사: 종료 코드 0.
- PR의 Windows PowerShell·PowerShell 7 및 제품 필수 CI 결과는 PR에서 확인한다. 로컬 검사는 macOS PowerShell 7.6.9 기준이다.

## 미완료 및 열린 질문

- 이번 변경은 제품 런타임 검증을 대체하지 않는다. DGX 실기와 로드맵의 기능 완료 여부는 별도 검증이 필요하다.
- 샌드박스의 Git 쓰기 권한 요청은 앞으로도 실행 환경 정책에 따라 필요할 수 있다. 스크립트 변경으로 권한 제한을 해제하지 않는다.
