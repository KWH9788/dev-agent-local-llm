# 독립 QA 개발 실행

격리된 개발 환경에서 합성 데이터만 사용한다. 기존 검증과 이력, 납품 승인은 유지된다. 새 기능은 별도 작업자를 실행해야 한다. 승인된 문서의 완료 생성본을 준비하고 개발 Compose의 backend, frontend와 PostgreSQL을 실행한다. Docker 호스트에서 프로젝트 루트를 기준으로 실행한다.

```bash
docker build -f infra/qa/NextBrowser.Dockerfile -t qa-next-browser:local .
docker build -f infra/qa/NextHurl.Dockerfile -t qa-next-hurl:local .
python3 scripts/runtime/qa_next_worker.py
```

작업자는 Docker CLI와 Python 표준 라이브러리를 사용한다. 모델 추론과 제품 코드는 컨테이너에서 실행한다. 앱 런타임은 backend/src/dev_agent/shared/artifacts.py의 고정 Python 또는 Node 이미지가 로컬에 있어야 한다. 실행기는 자동으로 이미지를 내려받지 않는다. API에 Docker 소켓을 전달하지 않는다. 한 작업만 처리할 때는 --once를 사용한다. 앱이 127.0.0.1의 8080 포트에서 시작하지 못하면 보류한다.

비전·클릭·검사 코드 생성은 DOCUMENT_MODEL 설정을 공유하고 계획과 독립 판정은 VERIFICATION_MODEL 설정을 사용한다. VERIFICATION_MODEL_URL을 비워 두면 CODE_MODEL 주소에서 설정된 검증 모델 ID를 요청한다. 개발 수정은 CODE_MODEL 설정을 사용한다. 두 모델을 동시에 제공할 수 있어야 한다. 외부 AI, 자동 모델 교체와 임의 주소 입력은 지원하지 않는다.

프로젝트 목록에서 독립 QA 열기를 선택한다. /qa-next에서 승인 생성본으로 새 실행을 예약한다. 단계 경계에서 일시정지·재개·중단을 적용한다. 진행 중인 모델 호출을 즉시 종료하지는 않는다. /qa-next/reports에서 단계별 증거와 PDF·ZIP을 확인한다. 한글 PDF는 Adobe Korea1 글꼴을 지원하는 뷰어가 필요하다.

상태 변화는 SSE로 전송하고 연결 장애 시 조회로 대체한다. 화면은 단계별 캡처이며 원격 제어를 허용하지 않는다. 입력 요소와 표시된 민감 영역은 저장용 캡처에서 가린다. 화면에 자유 텍스트로 표시된 개인정보와 모델 입력 전체의 비식별성을 보증하지 않는다. 실제 고객 정보나 비밀값을 넣지 않는다.

새 실행에서 통과한 수정본은 독립 실행 기록에 남고 기존 제품의 생성본을 덮어쓰지 않는다. 비교용 통과 기록을 운영자 승인으로 사용하지 않는다.
