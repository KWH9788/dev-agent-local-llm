# 승인 문서 기반 코드 생성

2026-11-09 두 DGX에서 지정 코드 모델을 기동하고, 승인된 합성 문서에서 앱·테스트·안내서 파일을 생성했다.
생성 앱은 예외·권한 응답 형식 검사에서 실패했다. [DGX 실기 검증 기록](../implementation/2026-11-09-dgx-live-code-verification.md)을 참고한다.

고객 역할을 수행하는 초기 운영자가 승인한 문서에서 생성한다. 생성 결과는 구현 완료나 납품 승인이 아니다.
생성 시작 시 현재 승인 문서 ID·버전을 다시 확인하고 문서 내용과 요구사항 ID를 결과에 보관한다.
이후 문서가 바뀌면 이전 결과는 이전 승인 문서의 기록이다. 새 문서는 별도 승인과 생성이 필요하다.

## 사용

백엔드는 `CODE_MODEL_URL`에 사설망의 숫자 IP 주소와 `/v1`을, `CODE_MODEL_ALLOWED_IP`에 같은 IP를 요구한다.
허용 모델은 `Qwen/Qwen3-Coder-30B-A3B-Instruct`다. 외부 AI 대체는 없다.
모델 서버의 ID는 응답에서 확인하지만 이 응답만으로 실제 가중치 리비전을 증명하지는 못한다.

프로젝트의 요구사항 문서에서 승인 후 `승인 문서로 코드 생성`을 선택한다.
진행 및 실패는 DB에 기록하며 컨테이너 재시작으로 중단된 요청은 실패로 표시한다.
결과가 준비되면 JSON을 내려받는다. 입력과 출력은 고객 데이터일 수 있으므로 신뢰하는 위치에 보관한다.
초기 구현은 Python 3.12 표준 라이브러리 웹 앱의 `app.py`, `test_app.py`, `README.md`만 제공한다.
초기 검사 환경은 외부 서비스와 영구 저장을 지원하지 않으며 `/tmp`는 일시 저장이다.
이 범위로 구현할 수 없는 요구사항은 모델에 실패 응답을 요청한다. 모델의 준수 여부는 별도 확인이 필요하며, 앱 실행·테스트 결과와 생성 성공을 구분한다.

## 생성 코드 검사

Linux Docker 환경에서 Docker를 사용할 수 있는 비관리자 사용자로 아래 명령을 실행한다. 출력 폴더는 존재하지 않는 새 경로여야 한다.

```bash
bash scripts/run-generated.sh /absolute/path/generation.json /absolute/path/new-result-directory
```

고정 Python 이미지에서 파일을 추출하고 Python 문법, `app.py`의 127.0.0.1:8080 실행,
생성된 테스트를 차례로 확인한다. 검사 컨테이너는 비관리자,
네트워크 없음, 읽기 전용 프로젝트 마운트와 루트 파일 시스템, 임시 파일 시스템, CPU·메모리·프로세스·시간 제한을 사용한다.
생성 파일과 로그는 실행 사용자만 읽을 수 있도록 보관한다. rootless Docker의 UID 매핑은 별도 검증이 필요하다.
`metadata.json`에 문서 ID·버전·요구사항 ID와 파일 SHA-256, `test.log`와 `test-exit-code.txt`에 결과가 남는다.
파일 해시는 내려받은 JSON 안의 기록과 비교한다. JSON 자체를 신뢰할 수 없다면 서버에 저장된 원본과도 비교해야 한다.
종료 코드 0은 앱이 기동하고 생성된 테스트가 적어도 하나 실행돼 통과했다는 뜻이다. 모델이 만든 테스트가
요구사항을 모두 검사한다는 뜻은 아니다. 별도의 요구사항별 검증과 실제 앱 확인이 필요하다.
테스트 실행 중 작업 폴더에 쓰지 못하므로 앱은 임시 데이터가 필요하면 `/tmp`를 사용해야 한다.

신뢰하는 운영자는 실행 결과를 같은 생성 기록이 있는 PostgreSQL에 보관할 수 있다. 실행으로 만들어진
`metadata.json`의 검사 ID와 생성 ID, 문서 버전, 요구사항 ID, 파일 해시가 연결된다.
저장소 루트에서 서비스에 사용하는 동일한 Compose 환경으로 실행한다.

```bash
COPYFILE_DISABLE=1 tar -C /absolute/path/new-result-directory -cf - metadata.json test-exit-code.txt test.log |
  docker compose -f infra/compose/compose.yaml exec -T backend python -m dev_agent.check_evidence
```

macOS의 tar에서는 `COPYFILE_DISABLE=1`로 파일에 붙은 별도 메타데이터 항목을 제외한다.
같은 검사 ID의 동일한 결과는 재전송할 수 있다. 변경된 결과나 저장된 생성본과 맞지 않는 참조는 거부한다.
이 기록은 생성 코드 실행기의 종료 코드와 로그를 보존한다. 별도의 독립 검증과 운영자 확인은 후속 단계다.

## 코드 모델 서버

`infra/compose/code-model.yaml`은 공식 모델 `Qwen/Qwen3-Coder-30B-A3B-Instruct`의
BF16 리비전 `b2cff646eb4bb1d68355c01b18ae02e7cf42d120`과 기존 vLLM 이미지 digest를 지정한다.
두 장비별 `code-model.env.example` 복사본과 외부 모델 캐시를 사용한다. 포트 8001은 코드 API,
29502는 노드 간 통신이다. 기존 문서 모델과 다른 포트이지만 동시 상주는 별도 실측이 필요하다.
모델 파일 검증·두 노드 실행·실제 코드 생성 결과는 구현 작업 기록에서 확인한다.
