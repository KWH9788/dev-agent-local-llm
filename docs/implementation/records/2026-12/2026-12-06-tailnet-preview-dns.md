# DGX 미리보기 이름의 최초 1회 DNS 연결

## 적용 결정

`CORE-002`·`CORE-006`의 승인본·생성본·직접 확인 연결과 기존 미리보기 실행 격리를 유지한다. [Tailscale 미리보기 설계](../../../planning/tailnet-preview.md)의 별도 테스트 환경에서 DNS 연결을 준비했다.

## 변경 내용

일반 브라우저에는 워커가 발급하는 `.test` 이름을 조회할 경로가 없다. DGX의 CoreDNS가 `preview-<16진수 32자리>.test`에 자동 응답하므로 관리자는 해당 구역의 제한 DNS를 한 번 등록한다. 생성 앱이나 검사 내용과 무관하며 연구자가 세션 이름을 등록할 필요가 없다. 맞지 않는 `.test` 이름은 `NXDOMAIN`, 다른 구역은 `REFUSED`를 반환한다. DNS의 이름 응답과 활성 세션·클라이언트 검사는 별개다.

전용 Compose는 비루트·읽기 전용 컨테이너에서 권한을 추가하지 않고 1053번을 사용하며, DGX의 지정 Tailscale IPv4에만 TCP·UDP 53번을 게시한다. 원본 실행 파일은 권한을 제거한 컨테이너에서 `operation not permitted`로 종료되어 특권 포트 파일 권한을 제외하고 복사했다. CI 체크아웃의 600 권한 때문에 컨테이너가 설정을 읽지 못한 문제는 이미지를 빌드할 때 읽기 전용 설정을 포함해 해결했다.

## 검증 결과

DGX ARM64의 Docker 29.6.2, Compose v5.2.0에서 CoreDNS 1.15.0을 구동했다. `bash scripts/tests/test-preview-dns.sh`가 종료 0으로 끝났다. 서로 다른 두 이름의 UDP·TCP IPv4 응답, AAAA 빈 응답, 관련 없는 `.test` 이름과 외부 DNS 조회의 거부를 확인했다. 이 검사를 `foundation-runtime`에 연결했다. DGX 증거는 `/home/data/dev-agent-preview-dns/compose-check.log`에 있다.

Mac에서 Tailscale을 경유해 DGX DNS를 직접 조회했다. 재시작 전과 후 UDP·TCP에서 `100.120.80.79`를 받았다. 테스트 사이트가 발급한 두 미리보기 주소를 순차적으로 직접 조회하고 얻은 IP로 HTTP 요청을 보냈다. 각각 200, 새 세션 실행 중 종료된 첫 주소는 421이었다. DGX `/home/data/dev-agent-preview-dns/two-sessions.log`에 결과가 있다. 기본 이름 조회에는 아직 해당 결과가 없다.

테스트 18576과 운영 8080은 `/projects`와 `/api/health/ready`가 각각 200이었다. 테스트 18576은 18579의 미리보기 워커와 테스트 화면 삽입 설정을 사용한다. 운영 8080의 리비전 `e9776f5`에는 실행 중인 운영 미리보기 워커와 운영 화면 삽입 설정이 없었다.

## 미완료 및 열린 질문

관리자 제한 DNS 등록과 일반 브라우저의 연속 미리보기 두 세션 검증이 남았다. 같은 세션의 새로고침, 새 세션의 쿠키·로컬 저장값 분리, 만료 주소의 HTTP 거부를 확인한 뒤 규칙을 유지한다. DGX 전체 재부팅과 8080 운영 미리보기는 이번에 확인하지 않았다.
