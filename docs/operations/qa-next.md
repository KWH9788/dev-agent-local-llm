# 독립 QA 개발 실행

기본값은 QA_NEXT_ACTIVE=1이다. 격리된 개발 환경에서 합성 데이터만 사용한다. 이전 QA 작업을 종료하고 DB와 증거를 백업한 뒤 Linux Docker 호스트의 저장소 루트에서 아래 명령을 실행한다. 실행 중인 세션을 중복 기동하지 않는다.

```bash
docker build -f config/qa/NextBrowser.Dockerfile -t qa-next-browser:local .
docker build -f config/qa/NextHurl.Dockerfile -t qa-next-hurl:local .
bash scripts/runtime/session/start-development.sh
```

작업자는 Docker CLI와 Python 표준 라이브러리를 사용한다. 모델 추론과 제품 코드는 컨테이너에서 실행한다. 앱 런타임은 src/backend/dev_agent/platform/shared/artifacts.py의 고정 Python 또는 Node 이미지가 로컬에 있어야 한다. 실행기는 자동으로 이미지를 내려받지 않는다. API에 Docker 소켓을 전달하지 않는다. 작업자를 분리해 실행할 때만 python3 scripts/runtime/qa-next/qa_next_worker.py --once로 한 건을 처리한다. 앱이 127.0.0.1의 8080 포트에서 시작하지 못하면 보류한다.

비전·클릭·검사 코드 생성은 QA_VISION_MODEL_URL과 허용 IP, ID를 사용한다. 주소를 비워 두면 DOCUMENT_MODEL 설정을 공유한다. 그 외에 계획과 독립 판정은 VERIFICATION_MODEL 설정을 사용한다. VERIFICATION_MODEL_URL을 비워 두면 CODE_MODEL 주소에서 설정된 검증 모델 ID를 요청한다. 개발 수정은 CODE_MODEL 설정을 사용한다. 두 모델을 동시에 제공할 수 있어야 한다. 외부 AI, 자동 모델 교체와 임의 주소 입력은 지원하지 않는다.

프로젝트 목록에서 독립 QA 열기를 선택한다. /qa-next에서 승인 생성본으로 새 실행을 예약한다. 단계 경계에서 일시정지·재개·중단을 적용한다. 진행 중인 모델 호출을 즉시 종료하지는 않는다. /qa-next/reports에서 단계별 증거와 PDF·ZIP을 확인한다. 한글 PDF는 Adobe Korea1 글꼴을 지원하는 뷰어가 필요하다.

상태 변화는 SSE로 전송하고 연결 장애 시 조회로 대체한다. 화면은 단계별 캡처이며 원격 제어를 허용하지 않는다. 입력 요소와 표시된 민감 영역은 저장용 캡처에서 가린다. 화면에 자유 텍스트로 표시된 개인정보와 모델 입력 전체의 비식별성을 보증하지 않는다. 실제 고객 정보나 비밀값을 넣지 않는다.

## 생성·검사와 납품

생성·검사 화면에서 자동 검사 요청을 누르면 빌드와 기동, 생성 테스트가 먼저 예약된다. 실행 실패는 동일 파일로 재현한다. QA는 승인된 정상·예외·권한 절차로 계획을 만들고 Chromium과 Hurl에서 검사한다. Observe, Click, Fill, Select를 지원하며 단일 대상 확인이 어려우면 보류한다. 수정 전에는 결함을 재현하고 수정 후에는 고정 계획으로 다시 검사한다. 수정본은 원본과 분리해 새 버전으로 저장하고 생성 테스트도 재실행한다. 자동 수정 예산은 한 계보에서 최대 3회를 공유한다. 새 실행 예약으로 초기화되지 않는다.

현재 버전의 검사와 실행 결과가 모두 통과해도 실제 앱 확인과 명시적 납품 승인이 필요하다. 이전 QA 기록은 생성·검사의 이전 QA 기록 보기에서 조회한다. 비교용 기록과 구 승인은 새 납품에 사용하지 않는다. QA 증거가 참조하는 프로젝트는 삭제할 수 없다.

## 복구

진행 중인 예약과 수정 작업을 종료하고 DB를 별도 데이터베이스에 복원하여 버전과 증거를 대조한다. 개발 세션을 종료한 후 .env에 QA_NEXT_ACTIVE=0을 지정하고 기존 검증 이미지가 준비된 상태에서 같은 세션 명령으로 다시 시작한다. /api/qa-next/runs/config 응답의 active와 화면을 대조한다. 새 이력과 시도 횟수는 삭제하지 않는다. 이전 엔진에서는 신규 증거로 납품할 수 없다. 재전환도 작업 종료와 모드 확인이 필요하다.
