# 승인 문서 기반 코드 생성

단일 사용자 기본 시작은 `bash scripts/runtime/session/start-development.sh`다. 앱과 실행·검증 작업자가 함께 동작하므로 웹에서 예약하면 자동 처리된다. 아래 개별 작업자 명령은 진단·개발용이다. 별도 관리자나 systemd/linger 설치는 필요하지 않다.

각 작업자는 백엔드 안에 전용 명령 프로세스를 시작해 Python 초기화를 공유한다. 제어는 일반 사용자 소유 0600 Unix socket으로만 전달하며 외부 포트나 Docker 권한을 추가하지 않는다. 세션 종료 시 전용 프로세스와 socket을 정리한다. 보류·종료 명령은 긴 작업과 독립적인 기존 CLI를 사용한다. 백엔드가 재시작돼 채널이 사라지면 개발 세션을 재시작한다. 개별 예약 실행 스크립트의 직접 호출은 기존 일회용 CLI를 사용한다.


2026-11-09 두 DGX에서 지정 코드 모델을 기동하고, 승인된 합성 문서에서 앱·테스트·안내서 파일을 생성했다.
생성 앱은 예외·권한 응답 형식 검사에서 실패했다. [DGX 실기 검증 기록](../implementation/records/2026-11/2026-11-09-dgx-live-code-verification.md)을 참고한다.

고객 역할을 수행하는 초기 운영자가 승인한 문서에서 생성한다. 생성 결과는 구현 완료나 납품 승인이 아니다.
생성 시작 시 현재 승인 문서 ID·버전을 다시 확인하고 문서 내용과 요구사항 ID를 결과에 보관한다.
이후 문서가 바뀌면 이전 결과는 이전 승인 문서의 기록이다. 새 문서는 별도 승인과 생성이 필요하다.

## 사용

운영의 [모델 자동 준비](model-lifecycle.md)가 설정돼 있으면 코드 생성 요청이 코드 모델을 자동 준비한다. 웹 사용자에게 모델 교체를 요청하지 않는다. 최초 호스트 관리기 설치와 사설 연결 설정은 운영 준비 단계다.

백엔드는 `CODE_MODEL_URL`에 사설망의 숫자 IP 주소와 `/v1`을, `CODE_MODEL_ALLOWED_IP`에 같은 IP를 요구한다.
[역할별 설정](role-models.md)의 `CODE_MODEL_ID`를 사용한다. 외부 AI 대체는 없다.
모델 서버의 ID는 응답에서 확인하지만 이 응답만으로 실제 가중치 리비전을 증명하지는 못한다.

프로젝트의 요구사항 문서에서 승인 후 `승인 문서로 코드 생성`을 선택한다.
진행 및 실패는 DB에 기록하며 컨테이너 재시작으로 중단된 요청은 실패로 표시한다.
실패 원인은 생성 조회의 `error`에 기록한다. 호출 실패·시간 초과는 `unavailable`·`timeout`, 토큰 한도 중단은
`response_truncated`다. 모델 서버 응답 규격, 응답 본문의 JSON 객체, 생성 파일·실행 환경 규격은 각각
`invalid_model_response`, `invalid_json_response`, `invalid_generated_files`로 표시한다.
결과가 준비되면 JSON을 내려받는다. 입력과 출력은 고객 데이터일 수 있으므로 신뢰하는 위치에 보관한다.
모델은 승인 문서에 맞춰 `python-3.12-stdlib` 또는 `node-22-stdlib`을 선택하고 `implementation.reason`에 이유를 기록한다.
Python은 `app.py`, `test_app.py`, `README.md`, Node는 `app.mjs`, `test_app.mjs`, `README.md`를 생성한다.
새 생성 응답은 런타임과 `implementation.interface`(`browser-static`·`browser-ui`·`http-api`)를 선택한다.
브라우저 생성 응답은 `implementation.storage`에 `localStorage` 또는 `none`을 명시한다. 누락이나 지원하지 않는 값은 생성 단계에서 거부한다. `none`은 기존 저장 미사용 형식으로 저장된다.
서버 API/공유 상태가 없는 기본 화면은 browser-static으로 생성한다. 시스템이 공통 Python 정적 호스트를 app.py로 제공하며 모델은 화면·이벤트·업무 상태·생성 테스트·README를 작성한다. 이 호스트는 GET/HEAD 화면·자산 제공만 하며 앱별 기능·API·업무 상태를 포함하지 않는다. 서버 기능이 필요한 앱을 정적 화면으로 바꾸지 않는다.
UI는 `static/index.html`을 포함하며 `static/` 아래 HTML·CSS·JS 자산을 최대20개까지 생성할 수 있다.
중첩 폴더는 허용하지만 절대/상위/숨김 경로·다른 확장자·파일/폴더 충돌은 거부한다. 각 파일 최대50000자,
전체 UTF-8 소스 최대500000바이트다. 모든 자산을 저장·해시에 포함하고 ZIP에도 동일하게 전달한다.
모델 응답의 소스 줄 배열은 들여쓰기·빈 줄을 보존해 문자열로 결합한다. 기존 문자열 파일 형식은 유지한다.
수정 모델은 changes에 바꿀 파일만 반환한다. 시스템이 나머지 원본·기술 선택을 보존해 병합하고 같은 파일 검증을 수행한다. browser-static의 제공 호스트는 수정 대상에서 제외한다. 앱별 기준·생성 테스트 의미·원래 유효한 독립 검사 계획은 수정하지 않는다.
앱이 자신의 표준 라이브러리 서버로 `/` 화면과 `/static/...` 자산을 제공한다. 외부 패키지·번들 빌드가 필요하지 않다.
예전 생성본의 기술 선택 기록이 없으면 기존 Python 형식으로 읽는다. 해당 기록은 화면에 표시한다.
현재 실행은 표준 라이브러리와 메모리 내 상태를 지원한다. 브라우저 앱은 현재 미리보기에서 새로고침해도 유지되는 `localStorage`를 사용할 수 있다. 서버의 `/tmp`는 일시 저장이다.
이 범위로 구현할 수 없는 요구사항은 모델에 실패 응답을 요청한다. 모델의 준수 여부는 별도 확인이 필요하며, 앱 실행·테스트 결과와 생성 성공을 구분한다.

## 공개 API 공식 문서 인계

세계은행 조회를 개발 미리보기에서 생성하려면 저장소 밖 `OFFICIAL_DOCS_DIR` 경로에 공식 문서 도구로 `world-bank.json`을 준비한다. Compose가 `.env`의 `OFFICIAL_DOCS_DIR`을 백엔드의 `/official-docs`에 읽기 전용으로 연결한다(미지정 시 빈 named volume `official_docs` 마운트). 캐시 파일은 백엔드 계정이 읽을 수 있어야 한다. `.env`에 `OFFICIAL_DOCS_DIR=<외부경로>`와 `WORLD_BANK_DOCS_CACHE=/official-docs/world-bank.json`을 설정해 개발 세션을 시작한다.

```sh
PYTHONPATH=src/backend python3 -m dev_agent.engines.development.generation.official_docs --cache "$OFFICIAL_DOCS_DIR/world-bank.json" refresh
```

설정 시 생성기가 승인된 요구사항별로 같은 캐시를 검색한다. 모델 입력은 승인 문서 `document`, 출처와 수집 버전이 있는 `official_documents`, 일치 항목이 있는 경우 `public_data_transport`를 담는다. 생성 상세 조회의 `official_api_context`에는 모델에 보낸 참고 자료와 미리보기 규격이 저장된다. 명시적으로 지정한 캐시가 깨졌거나 읽을 수 없으면 `official_documents_unavailable`로 실패를 기록한다. 캐시 수집과 갱신은 공식 문서 도구로 실행한다. 생성 앱의 실제 호출은 [미리보기 설정](delivery.md#임시-미리보기)을 따른다.

## 생성 코드 검사

Linux Docker 환경에서 Docker를 사용할 수 있는 비관리자 사용자로 아래 명령을 실행한다. 출력 폴더는 존재하지 않는 새 경로여야 한다.

```bash
bash scripts/runtime/execution/run-generated.sh /absolute/path/generation.json /absolute/path/new-result-directory
```

고정 Python 이미지에서 파일·해시·런타임을 검증하고 선택한 고정 Python/Node 이미지에서 문법·import,
127.0.0.1:8080 기동, 생성 테스트를 각각 별도 컨테이너로 확인한다. import 시 서버가 실행되면 빌드 검사를 실패 처리한다. 검사 컨테이너는 비관리자,
네트워크 없음, 읽기 전용 프로젝트 마운트와 루트 파일 시스템, 임시 파일 시스템, CPU·메모리·프로세스·시간 제한을 사용한다.
생성 파일과 로그는 실행 사용자만 읽을 수 있도록 보관한다. rootless Docker의 UID 매핑은 별도 검증이 필요하다.
독립 HTTP 검사와 미리보기의 앱 마운트는 서버 소스·정적 자산만 포함한다. 생성 테스트·검사 계획·문서·작업자 토큰은 포함하지 않는다.
`metadata.json`에 문서 ID·버전·요구사항 ID와 파일 SHA-256, `test.log`와 `test-exit-code.txt`에 결과가 남는다.
파일 해시는 내려받은 JSON 안의 기록과 비교한다. JSON 자체를 신뢰할 수 없다면 서버에 저장된 원본과도 비교해야 한다.
종료 코드 0은 앱이 기동하고 생성된 테스트가 적어도 하나 실행돼 통과했다는 뜻이다. 모델이 만든 테스트가
요구사항을 모두 검사한다는 뜻은 아니다. 별도의 요구사항별 검증과 실제 앱 확인이 필요하다.
테스트 실행 중 작업 폴더에 쓰지 못하므로 앱은 임시 데이터가 필요하면 `/tmp`를 사용해야 한다.
모든 단계는 네트워크 없음·읽기 전용 루트·읽기 전용 해당 실행 폴더·권한 제거·프로세스 64개·메모리 256MiB·CPU 1개 제한을 사용한다.
검사 전체는 120초, import 검사는 4초, 기동 검사는 20초 한도다. 실행 전 고정 런타임 이미지를 준비하는 운영자 단계에서 공개 이미지 다운로드를 허용한다.
고객 앱 실행 중에는 패키지 설치와 외부 AI 연결을 포함한 외부 네트워크 접근이 차단된다.

## 화면에서 실행 예약

생성 파일 아래의 `격리 실행 예약`은 현재 승인 문서와 연결된 생성본만 예약한다.
실행 예약부터 종료까지 전역 처리 슬롯을 점유한다. 실행기 연결 대기 중에는 화면에서 예약을 취소할 수 있다.
서버가 시작한 백엔드와 같은 Compose 환경을 사용하는 Docker 호스트에서 운영자가 실행기를 시작한다.

```bash
bash scripts/runtime/execution/execution-worker.sh "${DEV_AGENT_WORKSPACE_ROOT:-/tmp/dev-agent-workspace}/execution"
```

한 예약만 처리하려면 화면에 표시된 실행 ID를 사용한다. 출력 경로는 새 경로여야 한다.

```bash
bash scripts/runtime/execution/run-queued-generation.sh RUN_UUID /absolute/path/new-execution-directory
```

실행기는 승인본을 다시 확인해 해당 예약을 한 번만 가져가고, 준비·빌드·기동·생성 테스트 단계와 로그를 DB에 기록한다.
호스트 실행기는 Docker를 제어하는 신뢰하는 운영자 도구다. API 컨테이너와 고객 앱에는 Docker 소켓이나 DB 자격 증명을 마운트하지 않는다.
고객 앱이 읽을 수 있는 호스트 마운트는 해당 실행 폴더와 고정 검사 스크립트다.
생성 파일과 원본 해시는 실행 단위로 고정된다. 화면에 생성 ID·승인 문서 버전·단계·종료 코드·최근 로그와 실행 이력을 표시한다.

실행기 작업 전체는 이미지 준비를 포함해 240초로 제한한다. DB 호출은 15초 한도다.
실행 중 서버 재시작은 진행 기록을 보존한다. 실행기가 5분간 기록을 갱신하지 않으면 해당 실행을 실패 처리하며 늦은 결과는 거부한다.
클라이언트가 실행 결과를 HTTP로 제출하는 API는 제공하지 않으며, 결과는 운영자 실행기가 DB CLI로 기록한다.

- `POST /api/projects/{project_id}/generations/{generation_id}/runs`는 UUID `request_id`로 예약한다.
- 같은 경로의 `GET`은 최근 실행 20개의 메타데이터를 조회한다.
- `GET .../runs/{run_id}`는 상태·종료 코드·로그를 조회한다.
- `POST .../runs/{run_id}/cancel`은 대기 중 예약을 취소한다.

`bash tests/runners/test-interview.sh`에서 두 런타임의 실제 실행기·HTTP 승인 보호·DB 기록 및 재생성 보존을 검사한다.
`bash tests/runners/test-code-runner.sh`는 쓰기·외부 네트워크·프로젝트 밖 파일 접근·자원 제한과 import 서버 시작 실패를 검사한다.

신뢰하는 운영자는 실행 결과를 같은 생성 기록이 있는 PostgreSQL에 보관할 수 있다. 실행으로 만들어진
`metadata.json`의 검사 ID와 생성 ID, 문서 버전, 요구사항 ID, 파일 해시가 연결된다.
저장소 루트에서 서비스에 사용하는 동일한 Compose 환경으로 실행한다.

```bash
COPYFILE_DISABLE=1 tar -C /absolute/path/new-result-directory -cf - metadata.json test-exit-code.txt test.log |
  docker compose -f config/compose/compose.yaml exec -T backend python -m dev_agent.engines.qa.verification.check_evidence
```

macOS의 tar에서는 `COPYFILE_DISABLE=1`로 파일에 붙은 별도 메타데이터 항목을 제외한다.
같은 검사 ID의 동일한 결과는 재전송할 수 있다. 변경된 결과나 저장된 생성본과 맞지 않는 참조는 거부한다.
이 기록은 생성 코드 실행기의 종료 코드와 로그를 보존한다. 별도의 [독립 검증·수정](verification.md)과 운영자 확인이 필요하다. 직접 확인과 최종 승인을 완료하면 [납품 ZIP](delivery.md)을 받을 수 있다.

## 코드 모델 서버

`config/compose/code-model.yaml`은 공식 모델 `Qwen/Qwen3-Coder-30B-A3B-Instruct`의
BF16 리비전 `b2cff646eb4bb1d68355c01b18ae02e7cf42d120`과 기존 vLLM 이미지 digest를 지정한다.
두 장비별 `code-model.env.example` 복사본과 외부 모델 캐시를 사용한다. 포트 8001은 코드 API,
29502는 노드 간 통신이다. 기존 문서 모델과 다른 포트이지만 동시 상주는 별도 실측이 필요하다.
모델 파일 검증·두 노드 실행·실제 코드 생성 결과는 구현 작업 기록에서 확인한다.
