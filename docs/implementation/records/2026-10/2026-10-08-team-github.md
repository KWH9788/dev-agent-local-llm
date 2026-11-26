# 팀 GitHub 자동화 작업 기록

## 적용 결정

- CORE-001, CORE-002: 팀 결정·작업 기록·PR 및 커밋 연결.
- CORE-003: 실제 검사 실패/성공 증거를 구분한다.
- CORE-004, CORE-006: PR 자동 병합은 핵심 결정·제품 요구사항 승인과 납품 승인을 대신하지 않는다.
- CORE-007: 동일 문제의 자동 수정 3회 제한 유지.
- CORE-005: 제품 추론 경로와 모델은 이번 Git 운영 변경 대상이 아니다.
- TEAM-001~005: 사용자 인터뷰로 확정한 자동화 범위.

## 변경 내용

Codex 지침, Start/Publish/Complete PowerShell 스크립트, PR 템플릿, 문서·공백 검사 및 실제 성공 gate, main 보호 설정 원본과 운영 문서를 추가했다. squash 병합 후 정확한 PR HEAD를 확인한 경우에만 로컬 브랜치를 삭제한다. 원격 잔존 브랜치는 SHA lease로 동시 변경을 보호한다.

## 검증 결과

- 환경: Git 2.51.2.windows.1, gh 2.92.0, PowerShell 7.6.5. 동작 테스트는 Windows PowerShell 프로세스에서 실행.
- `scripts/test-team-workflow.ps1`: 최신 main에서 생성, 이름 충돌 거부, 변경 있는 시작 거부, 미선택 파일 publish 거부, 미병합/다른 HEAD 정리 거부, squash 병합 후 로컬·원격 정리, main publish 거부를 통과했다. PR 목록이 비어 있을 때 생성하고 기존 PR을 갱신하는 경로도 통과했다. 이 테스트는 decision-structure CI job에서도 실행한다.
- 실제 검사에서 결정 ID 누락 및 trailing whitespace가 실패하는 것을 확인했다.
- 로컬 문서 검사 및 git diff --check 통과. 실제 PR CI·병합·정리 결과는 이 변경을 인계하는 PR 본문에 최종 기록한다.
- 일반 파일 쓰기는 Windows 폴더 보호로 실패하여 Git 패치로 적용했다.
- gh repo view의 미지원 JSON 필드는 REST API 조회로 대체했다.
- 보호 설정 API 첫 요청은 contexts와 checks 동시 지정으로 HTTP 422를 반환했다. checks만 사용하도록 수정해 API 적용 및 재조회에 성공했다. 관리자 적용, 승인 0명, 최신 main 및 필수 검사 3개, 자동 병합·원격 삭제 활성화를 확인했다.

- 첫 CI 실행 37753664229에서 모든 동작 assertion은 통과했으나 마지막 의도적 실패의 native 종료 코드가 남아 job이 실패했다. required-checks도 실패하여 병합이 차단됨을 확인했다. 모든 assertion 통과 후에만 명시적으로 exit 0 하는 방식으로 수정했으며 실패 assertion은 계속 예외로 종료한다.

## 미완료 및 열린 질문

GitHub 보호 설정은 적용·재조회 완료. PR 검사·자동 병합·원격 삭제·로컬 정리는 PR에서 확인 예정이며 이 기록 작성 시 미실행이다. 제품 기능 테스트는 제품 구현 시 추가해야 한다. 로컬 정리는 실행 중인 Codex 또는 Complete 호출이 필요하다.

이번 작업의 실행 환경 예외: 일반 샌드박스는 런타임 파일 사용 중 오류(os error 32)로 초기화에 실패했다. 사용자는 이번 작업에 한해 샌드박스 밖 PowerShell의 파일 수정·검증·PR·병합·정리를 승인했다. 향후 우회는 별도 사용자 승인 규칙을 따른다.
