# 작업 단계에 따른 자동 모델 준비

## 적용 결정

- CORE-005: 지정 모델·고정 로컬 가중치·사설 주소를 유지하고 요청 역할에 따라 기존 두 DGX 모델을 자동 준비한다. 양자화·외부 대체·장비별 역할 고정은 추가하지 않는다.
- CORE-001·002·004: 현재 승인 문서와 작업 슬롯을 유지한 상태에서 코드 모델을 준비한다. 준비 실패·중단을 생성 성공이나 사용자 승인으로 처리하지 않는다.
- CORE-003·006·007: 모델 준비와 추론·앱 실행·독립 검증을 구분하고 실패를 기록한다. 모델 준비가 검사 기준이나 수정 횟수를 바꾸지 않는다.

## 변경 내용

계획 채택 전 일반성 검토:

- 일반 원인: 애플리케이션이 지정 모델 API를 직접 호출하지만 장비의 모델 수명주기를 관리하는 기능이 없다. 문서 모델만 상주하면 승인 후 코드 생성이 연결 설정 또는 서버 중지로 실패한다.
- 공통 원리·범위: 신뢰하는 호스트 관리기가 정해진 두 역할만 받아 고정 Compose 구성으로 모델을 준비한다. 앱은 준비 완료와 실제 모델 ID를 확인한 뒤 기존 추론을 한 번 수행한다. 이미 준비된 모델은 재기동하지 않는다. 다른 역할 요청은 자동 전환하며 실패 시 기존 역할 복구를 시도한다. 특정 프로젝트·승인 버전·평가 정답으로 분기하지 않는다.
- 책임/정보 경계: 사용자는 인터뷰·승인·생성 요청만 수행한다. 호스트 관리기는 역할만 받고 고객 대화·문서·소스는 받지 않는다. Docker/SSH 권한과 모델 관리 토큰은 백엔드·생성 앱에 전달하지 않는다. 백엔드는 별도의 준비용 인증 토큰만 사용한다.
- 변경 전 판별 방법: 코드 요청→코드 준비→추론, 재요청의 불필요한 재기동 방지, 다음 문서 요청의 자동 복귀, 잘못된 역할/인증/구성 거부, 동시 전환 거부, 기동 실패·복구 실패·시간 초과·관리기 재시작을 검사한다. 기존 실제 PostgreSQL 승인·잠금·실패 보존과 UI 대기 표시 회귀를 유지한다. DGX에서는 합성 요청의 문서→코드→문서 전환과 실제 지정 모델 추론을 확인한다.
- 미검증 범위: 두 모델 동시 상주와 로딩 시간 단축은 목표가 아니다. 실제 전환·운영 자동 시작·고객 생성 결과는 각각 별도 증거로 판정한다.

호스트 관리기는 기존 Docker 실행기와 같은 신뢰 경계의 운영 도구다. Python 표준 라이브러리와 기존 Docker/SSH를 사용하며, 모델 준비 API에는 명령·경로·모델 ID를 입력할 수 없다. 운영자가 처음 한 번 설치하는 서비스이며 사용자의 매 작업마다 모델 교체를 요구하지 않는다.

## 검증 결과

- 2026-11-12 사용자 관리자 인증 후 전용 시스템 서비스 active/enabled·UID 1000·Docker GID 988을 확인했다. 기존 사용자 unit의 enable 링크와 이 작업에서 추가한 linger를 정리했다. 실제 문서/코드 관리 권한은 backend가 아닌 이 운영자 서비스에 있다.
- 운영 연결 활성화 결과 11개 테이블의 데이터·DB 컨테이너 보존과 `mode=automatic`을 확인했다. 운영 화면은 실제 Chromium에서 준비 안내가 표시되고 페이지/콘솔 오류·쓰기 요청이 0건이었다.
- 승인 v5 생성 `c8ec7ec6-14e6-4826-bf12-cecd0276d456`이 문서 모델을 자동 중지하고 두 DGX에서 지정 코드 모델을 기동했다. 실제 등록 ID `Qwen/Qwen3-Coder-30B-A3B-Instruct`를 확인했고, 준비를 포함해 528.932499초 후 completed가 됐다. `python-3.12-stdlib`의 `app.py`·`README.md`·`test_app.py` 3개와 저장된 파일 SHA256이 일치했다. 이는 코드 생성 성공이며 생성 앱의 요구사항 충족 판정은 아니다.
- 이어진 합성 요청이 제품의 문서 추론 경로를 호출해 코드→문서 모델 자동 복귀와 `Qwen/Qwen3.6-35B-A3B`의 실제 응답을 확인했다. 184.116초 후 ready/document였고 고객 대화·문서 쓰기는 없었다. 운영 증거의 `document-return-result.json`은 passed=true다. 새 생성이나 수동 모델 교체 없이 기존 작업 결과를 확인했다.
- 2026-11-17 중단 후 재확인: 관리기 active/enabled·UID 1000·Docker 그룹·재시작 횟수 0, 실패한 사용자 unit 비활성·Linger=no, automatic/ready/document였다. 운영 API·화면은 모두 `e99bbf52ab1b77bff65c8e300202e3bb76351db5`, API·DB ok·문서 모델 available이었다. 기존 Docker Chromium 검사도 종료 0이며 실제 상황판·프로젝트·v5 승인 화면과 모델 자동 준비 안내, 쓰기 요청·페이지/콘솔 오류 0건을 확인했다.
- 같은 날 기존 승인 시각·문서 내용·생성 파일 해시·작업 잠금 해제를 실제 backend 컨테이너에서 재확인했다(종료 0). 승인된 새 생성 1건만 제외한 11개 테이블의 전체 행 수·내용 해시는 활성화 전과 같았다. 기존 대화·문서·승인·실패 기록을 보존했으며 고객 앱 실행·검증은 추가하지 않았다.

- PR #29의 필수 CI 6개 성공과 병합을 확인했다. 백엔드 84개·프런트엔드 9개, 실제 CPU Docker의 두 역할 head/worker 자동 전환·동일 모델 재사용이 통과했다. 운영 앱 `d95969f` 반영과 기존 11개 테이블 데이터 보존도 확인했다.
- 최초 관리기 설치는 systemd가 `WorkingDirectory`의 인용된 값을 절대 경로로 해석하지 못해 종료 3으로 중단됐다. 그 시점에는 모델·앱 연결 설정을 바꾸지 않았다. PR #30에서 불필요한 WorkingDirectory를 제거하고 실제 systemd parser의 정상/거부 사례를 필수 CI에 연결했으며 6개 검사 성공·병합 후 운영 앱을 `e99bbf5`로 반영했다. [systemd 실행 환경](https://freedesktop.org/software/systemd/man/latest/systemd.exec.html)과 [설정 문법](https://www.freedesktop.org/software/systemd/man/257/systemd.syntax.html)을 참고했다.
- 수정 후 사용자 서비스의 실제 Docker 진단은 기존 user manager에 supplementary group이 없어 권한 거부됐다. 사용자 승인과 관리자 인증으로 전용 시스템 unit 하나를 등록하되 기존 data UID·Docker 그룹을 유지했다. socket·NoNewPrivileges·SSH 보호를 약화하지 않았다. 비밀값 없는 시스템 unit 예시를 추가했으며 2026-11-17 실제 systemd parser 수락과 설치된 unit 일치를 확인했다(종료 0). parser는 별개 root 전용 unit 2개의 읽기 제한도 출력했으며 해당 서비스는 변경하지 않았다.
- 모델 복구는 실패 작업의 재시작이 아니므로 복구 안내가 작업을 자동 재시도한다고 읽히지 않도록 분리했다. 실제 GPU 전환과 활성화 성공은 위 운영 증거로 별도 확인했다.

- `git diff --check`, `bash -n scripts/models/install-model-manager.sh scripts/runtime/run-queued-verification.sh scripts/tests/test-interview.sh`, Python AST 구문 검사, `pwsh -NoProfile -File scripts/check-decisions.ps1`: 종료 0. 제품 실행 검사와 구분한다.
- 2026-11-17 운영 문서·unit 예시 변경 후 `git diff --check`와 `pwsh -NoProfile -File scripts/check-decisions.ps1`을 다시 실행해 종료 0을 확인했다. 이 문서 검사는 제품 기능 판정으로 확대하지 않는다.
- 확인한 호스트 환경은 DGX Python 3.12.3, Docker 29.6.2·Compose 5.2.0이다. 시스템 서비스는 사용자 linger에 의존하지 않는다.
- 모델 준비 모형/HTTP·실제 PostgreSQL·화면 검사와 실제 CPU Docker Compose head/worker의 문서→코드→재사용→문서 자동 전환·정확한 역할의 추론 검사는 기존 필수 CI에 연결되어 통과했다. 실제 두 DGX GPU 시험과 구분한다.
- 비공개 운영 증거는 DGX `/home/data/dev-agent-deployments/2026-11-12-8080-model-manager-e99bbf5`와 `latest-browser-directory.txt`가 가리키는 재확인 폴더에 있다. token·환경 파일·DB dump는 저장소와 채팅에 옮기지 않는다.

## 미완료 및 열린 질문

- 전체 DGX 호스트 재부팅 후 자동 기동은 미실행이다. enabled와 SSH 종료 후 지속 실행을 전체 재부팅 검증으로 해석하지 않는다.
- 생성된 고객 앱의 실행·독립 요구사항 검증·운영자 납품 승인은 이번 모델 준비 검증에서 실행하지 않았다. 기존 생성 실패 이력은 보존했다.
- 실제 가중치 로딩 중에는 수 분의 준비 시간이 필요하며 화면에 진행을 표시한다.
