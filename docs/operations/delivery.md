# 생성 앱 직접 확인과 결과물

Linux Docker 호스트에서 `bash scripts/runtime/session/start-development.sh`를 시작하면 실행·검증·임시 미리보기 작업자가 함께 동작한다. 별도 관리자나 서비스 등록은 필요하지 않다.

## 웹 사용 흐름

1. 현재 승인 문서로 코드를 생성하고 독립 검증을 예약한다. 수정이 있으면 최신 생성본을 선택한다.
2. `미리보기 시작` → `새 화면에서 앱 열기`로 직접 조작한다. 새 UI 생성본은 HTML·CSS·JS 자산을 함께 제공한다. HTTP API 앱은 해당 경로 또는 API 클라이언트로 확인한다. 이 기능이 기존 API 앱에 화면을 자동 추가하지는 않는다.
3. 승인 시나리오의 절차·기대값을 확인하고 각 결과를 기록한다. 직접 확인했을 때만 체크하고 현재 코드의 최종 승인을 명시한다.
4. 앱·실행 안내·검사 결과 ZIP을 받는다. 소스·생성 테스트·README, 승인 문서, 독립 검사·결함·수정 이력, 사용자 확인, 파일 SHA256과 실행 안내를 포함한다.

자동 검사가 실패·보류·미실행이거나 직접 확인이 빠졌으면 ZIP 내보내기를 거부한다. 승인 문서·코드·검사 버전이 바뀌면 과거 확인은 현재 승인 근거로 재사용하지 않는다. 기존 생성 JSON 다운로드는 검증 전 코드 확인용으로 유지한다.

## 미리보기에서 발견한 문제

미리보기에서 증상을 제출하면 제보를 당시 생성본·승인본에 연결한다. 승인 기준에 해당하는 결함은 격리 실행에서 재현된 경우 수정·재검사한다. 요구 변경은 문서 편집과 재승인으로 이어지고, 재현이 불완전하거나 기존 검사 기준에 연결할 수 없는 경우에는 보류한다. 수정이 끝나면 새 버전의 미리보기에서 확인한다. [구현과 검증 기록](../implementation/records/2026-11/2026-11-19-preview-defect-requests.md)

## 임시 미리보기

기본 포트는 8089이며 `.env`의 `PREVIEW_PORT`·`BIND_ADDRESS`를 사용한다. 개발 화면과 별도 오리진으로 연다. 생성 코드는 네트워크 없음·읽기 전용·비root·자원 제한 컨테이너에서 동작하며 별도 신뢰 관측 컨테이너가 같은 loopback의 HTTP만 중계한다. 백엔드와 생성 앱에는 Docker 소켓·DB 자격 증명을 전달하지 않는다.

동시에 1건, 최대30분이며 개발 세션 종료·앱 중단·현재 승인본 변경·명시 종료 시 중단한다. 메모리 데이터는 종료 시 사라진다. `localStorage`를 사용하는 생성본은 미리보기마다 고유한 `preview-….localhost` 주소를 받는다. 같은 브라우저의 현재 주소에서는 새로고침 후 유지되며, 다시 시작한 미리보기나 다른 프로젝트는 새 저장 공간을 사용한다. 이 브라우저 저장 영역은 운영 DB와 분리된다.

저장 미리보기는 개발 호스트의 `127.0.0.1:PREVIEW_PORT`에서만 연다. 원격 DGX 사용 시 브라우저를 여는 PC에서 같은 포트를 SSH로 전달한다. 기본 포트의 예는 `ssh -N -L 8089:127.0.0.1:8089 <개발호스트>`다. 제품의 새 탭 링크를 열면 Chromium이 `.localhost` 주소를 전달한 로컬 포트로 연결한다. [RFC 6761의 localhost 동작](https://www.rfc-editor.org/rfc/rfc6761.html#section-6.3)

자산의 동시 전달은 4개이며 슬롯을 최대 8초 기다린다. 요청 수나 페이지 표시만으로 직접 확인 완료를 자동 생성하지 않는다.

외부 공개 데이터 통신은 세계은행 Indicators API v2 WDI 관측값 조회를 지원한다. 개발자는 `.env`의 `PREVIEW_WORLD_BANK_GENERATION`에 현재 승인본의 생성 UUID를 지정하고 개발 세션을 시작한다. 해당 생성본의 미리보기는 개발 호스트의 loopback에서 열린다. 원격 브라우저를 쓰면 개발 화면 포트와 미리보기 포트를 함께 전달하고 개발 화면을 로컬 주소로 연다.

미리보기 브라우저는 `GET /_dev_agent/public-data/world-bank/observations`에 대문자 세 글자 국가 코드 `country`, 지표 코드 `indicator`, 네 자리 연도 `year`를 전달한다. HTTP 200 응답의 `observations`에는 `country`, `indicator`, `year`, `value`를 가진 관측값 하나 또는 빈 배열이 들어간다. 입력 오류는 400, 공급자 응답 오류는 502, 시간 초과는 504다. 게이트웨이는 고정 HTTPS 목적지에 이 세 값만 보내며 전체 호출을 8초, 상류 본문을 128 KiB로 제한한다. 화면에 데이터를 표시할 때 [세계은행 이용 조건](https://data.worldbank.org/summary-terms-of-use)에 맞게 출처를 표시한다.

이 통신 경로의 사용 범위는 개발 미리보기다. 생성 파일 실행기와 독립 브라우저 검사에 외부 API를 연결하는 작업은 대기 중이다.

UI를 열 수 있다는 사실과 요구사항별 독립 UI 자동 검사 통과는 다르다. 새 UI 생성본은 승인본 기반 형식6의 브라우저 계획으로 검사하며 기존 형식5도 읽는다. 수정본은 같은 검사 기준으로 재검증한다. 관측 화면·콘솔 오류·실제 상태와 코드·검사 해시를 기록하며 ZIP에도 포함한다. 미지원 시나리오를 HTTP 검사로 통과 처리하지 않는다. 독립 검사·사용자 확인이 빠진 UI 앱은 납품 ZIP 완료 조건을 충족하지 못한다.

## 검사

`bash tests/runners/test-interview.sh`에 실제 DB의 승인·버전 경계·ZIP 내용 검사와 Python/Node의 실제 격리 미리보기·HTTP·명시적 합성 확인·ZIP 연결 검사를 포함한다. 합성 검사용 승인은 실제 고객의 확인을 대신하지 않는다.

개발 브라우저 회귀는 고정 Playwright1.56.0 이미지·패키지로 실제 CSS·중첩 JS 모듈·클릭·상태·입력 오류·초기화·새로고침·종료·새 세션을 확인한다. 이미지와 패키지 버전 일치는 [공식 Docker 지침](https://playwright.dev/python/docs/docker)을 따른다. 이 개발 검사를 제품의 독립 UI 검사나 최종 평가 성공으로 확대하지 않는다.

같은 필수 검사에 실제 UI 결함→모형 코드 수정→원래 브라우저 계획 재실행→미리보기→명시적 합성 확인→ZIP·재기동 보존을 포함한다. 제품 브라우저 검사기와 고정 개발 회귀는 같은 고정 이미지(`infra/browser`)를 사용하되 검사 기준·모델 입력은 분리한다.

## 테스트 화면 안의 미리보기와 직접 확인

Tailscale 접속 기기에서 운영 미리보기를 여는 계획과 후속 외부 접속 범위는 [Tailscale 운영 미리보기 설계](../planning/tailnet-preview.md)에 기록한다. 아래는 현재 실행 조건이다.

`PREVIEW_FRAME_ANCESTOR`는 기본값이 비어 있다. 시스템 화면에서 앱을 삽입할 수 없으며 미리보기의 새 창 링크를 사용한다. 기본 테스트 모드에서는 시스템의 정확한 `http://127.0.0.1:<포트>`를 지정할 수 있다. 미리보기 워커는 루프백에 바인딩되고 두 포트는 달라야 한다. 프런트엔드 이미지와 워커에 같은 값을 적용한다. 생성 앱은 별도 오리진과 기존 실행 격리에서 동작한다.

직접 조작 결과는 열어 본 미리보기의 생성본과 승인 시나리오에 저장한다. ‘문제 있음’은 연구자 관측이다. 결함 재현은 미리보기 개선 요청 경로를 사용한다. 기존 최종 승인과 ZIP은 현재 버전의 모든 필수 증거가 있어야 진행된다.


## 별도 DGX의 Tailscale 미리보기 테스트

테스트 설정의 `BIND_ADDRESS`에는 DGX의 Tailscale IPv4, `PREVIEW_TAILNET_CLIENTS`에는 허용할 기기의 Tailscale IPv4를 쉼표로 구분해 적는다. `PREVIEW_FRAME_ANCESTOR`는 이 바인딩 주소와 `HTTP_PORT`를 포함한 정확한 HTTP 오리진으로 지정한다. `PREVIEW_PORT`는 시스템 화면과 별도로 잡는다. 워커와 Compose 백엔드는 같은 설정을 읽으며, 프런트엔드는 프레임 허용 오리진을 빌드에 사용한다. 준비된 URL은 세션마다 다른 `preview-<식별자>.test`다.

`PREVIEW_TAILNET_CLIENTS=all`은 기기별 목록 없이 Tailscale 정책이 이 미리보기 포트에 허용한 기기를 받는다. 이 모드는 Linux의 `tailscale0`에서만 연결을 받으며 Tailscale IPv4 범위와 현재 세션의 호스트 이름을 확인한다. 기기 목록을 지정하면 기존과 같이 해당 IPv4만 허용한다. 브라우저 접속은 승인된 DNS 설정에서 미리보기 이름을 DGX의 Tailscale IPv4로 해석해야 한다. 세계은행 데이터를 사용하는 기존 개발 미리보기는 루프백 실행 경로를 사용한다.

### 미리보기 DNS 최초 설정

DGX에서 `PREVIEW_DNS_ADDRESS`에 장비의 Tailscale IPv4를 지정하고 전용 Compose 프로젝트를 시작한다. TCP·UDP 53번을 그 주소에만 바인딩하며 `.test`의 미리보기 이름 형식에만 해당 IPv4를 반환한다. DNS 응답은 호스트를 찾는 용도다. 현재 활성 세션과 허용 기기는 미리보기 HTTP가 검증한다.

```bash
export PREVIEW_DNS_ADDRESS=$(tailscale ip -4)
docker compose -p dev-agent-preview-dns -f config/compose/preview-dns.yaml config --quiet
docker compose -p dev-agent-preview-dns -f config/compose/preview-dns.yaml up -d --build
```

기존 `.test` 설정이 있는지 확인한 뒤, 관리자가 `test`에만 적용되는 제한 DNS로 DGX 주소를 한 번 등록한다. 일반 Tailscale 기기로 테스트 미리보기 두 세션을 차례로 열어 확인한다. 검증이 성공하면 규칙과 DNS 서비스를 유지하고, 세션 발급·종료·앱 재배포 시에는 같은 규칙을 사용한다. 실패해 되돌릴 때는 추가한 분할 DNS 규칙을 먼저 제거한 다음 전용 Compose 프로젝트를 종료한다. 운영 8080에 적용하는 절차는 별도다. [Tailscale 제한 DNS](https://tailscale.com/docs/reference/dns-in-tailscale#restricted-nameservers)
