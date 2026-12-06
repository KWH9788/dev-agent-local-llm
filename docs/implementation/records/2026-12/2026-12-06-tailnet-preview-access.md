# 테스트 미리보기의 Tailscale 접근 정책

## 적용 결정

사용자가 DGX 미리보기 포트에 접속 가능한 Tailscale 사용자로 테스트 접근 범위를 확대했다. [Tailscale 미리보기 설계](../../../planning/tailnet-preview.md)와 `CORE-002`·`CORE-006`의 버전 연결·직접 확인 기준을 유지한다.

## 변경 내용

기기별 IPv4 등록을 생략하려면 테스트 설정에 `PREVIEW_TAILNET_CLIENTS=all`을 사용한다. DGX는 Tailscale 정책이 허용한 연결을 `tailscale0`에서 받으며 Tailscale IPv4 범위와 활성 세션 이름을 확인한다. 정확한 상위 화면 주소, 생성 앱 실행 격리, 기존 IPv4 목록·루프백 모드도 유지한다. 생성 앱의 내용과 무관하게 같은 정책을 사용한다.

## 검증 결과

DGX ARM64의 네트워크 차단 Docker에서 미리보기 검사 7개가 종료 0으로 통과했다. 메모리형·저장형의 목록 모드와 정책 모드를 비교하고 허용·비허용 소스, 만료 호스트와 프레임 허용 정책을 검사했다. 같은 검사 파일은 기존 필수 `interview-runtime`에서 실행한다.

별도 DGX 테스트 워커에 적용한 후 Mac에서 현재 미리보기의 HTTP 200과 만료 주소의 421을 확인했다. DGX에 `100.120.80.79%tailscale0:18579` 리스너가 기동했고 `127.0.0.1`을 출발지로 한 요청은 HTTP 응답 없이 종료됐다. 적용 파일과 복원용 설정은 DGX `/home/data/dgx-tailnet-first/tailnet-policy-preview.6thioh`에 저장했다.

## 미완료 및 열린 질문

관리자 기기와 Windows에서의 브라우저 조작은 이번에 직접 확인하지 않았다. 운영 8080의 리비전은 `c1425af`로 확인했으며 운영 적용 범위에는 포함하지 않았다.
