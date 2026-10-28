# Frontend 작업 지침

## Module Context

고객 인터뷰·승인과 운영자의 실행 상태·검증 증거 확인 화면을 구현한다. 상태의 기준은 백엔드 기록이다.

## Tech Stack & Constraints

React 19.3.0, Vite 8.3.4, npm 10.9.9를 사용한다. Docker 빌드에서 `npm ci`, `npm run build`를 실행한다. 명령은 [운영 문서](../docs/operations/foundation.md)를 따른다.

개발 실행·빌드·테스트는 [루트 Docker 개발 환경 지침](../AGENTS.md#docker-개발-환경)에 따라 구성한다. Node와 패키지 관리자 버전을 기록하고 잠금 파일을 관리한다. 호스트의 node_modules를 컨테이너와 공유하지 않으며, 코드 변경 반영과 브라우저에서의 API 연결을 확인한다.

## Implementation Patterns

- 승인 요청과 응답에 대상 문서 버전을 연결하고 화면에도 승인 대상을 표시한다.
- 자동 테스트 결과와 사람의 확인 결과를 별도로 표시한다.
- 요구사항 이행 상태에서 관련 증거를 확인할 수 있게 한다.
- 보일러플레이트·네이밍 관례는 아직 없다. 첫 기능에서 API 타입과 상태 표현을 정하고 재사용한다.

## Testing Strategy

Docker 빌드에서 npm test(Node 내장 러너)와 npm run build를 실행한다. npm test는 사설 HTTP 주소에서의 요청 ID 생성과 프로젝트 삭제 시 임시 편집 데이터의 분리·정리를 검사한다. bash scripts/test-interview.sh는 nginx 경유 프로젝트·인터뷰 API와 저장 보존을 검사한다. 브라우저 렌더링·입력·새로고침은 별도로 확인한다.
버전 변경 후 승인, 실패·미확인 표시, 운영자 확인 기록의 흐름을 검사한다. 버튼 숨김 검사는 서버 권한 검증을 대체하지 않는다.

## Local Golden Rules

- 예시 데이터와 실제 검증 결과를 구분한다. 시연을 위해 실제 통과 상태를 조작하지 않는다.
- 재접속 시 서버 상태를 조회하고 이전 화면 상태만으로 완료·승인을 확정하지 않는다.
