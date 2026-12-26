# 작업별 모델 자동 준비

웹 사용자는 모델을 직접 교체하지 않는다. 인터뷰·초안 요청은 문서 모델, 승인본의 코드 생성·수정은 코드 모델을 자동 준비한 뒤 기존 추론을 수행한다. 준비된 같은 모델은 재기동하지 않으며 다음 작업이 다른 역할이면 자동 전환한다. 검증은 [역할별 설정](role-models.md)에 따라 코드 서버를 공유하거나 별도로 준비된 서버를 사용한다. 자동 전환 중에는 운영자가 설정한 모델을 임의로 바꾸지 않는다.

두 DGX의 현재 검증된 설정은 문서/코드 모델 중 하나를 상주시킨다. 자동 전환은 두 모델의 동시 상주나 로딩 시간 단축을 뜻하지 않는다. 준비 중에는 화면에 역할·대기·복구 상태를 표시한다.

## 운영자 최초 설치

관리기는 신뢰하는 Linux Docker 호스트에서 운영자 계정으로 실행하는 상시 서비스다. 기존 실행/검증 호스트 실행기와 같은 권한 경계이며 Python 표준 라이브러리와 호스트 Docker/SSH만 사용한다. 백엔드와 생성 앱에는 Docker 소켓·SSH 키를 전달하지 않는다.

1. `config/model-manager/config.example.json`을 저장소 밖의 비공개 파일로 복사한다. 모델별 고정 Compose/환경 파일의 절대 경로, worker SSH 대상과 승인된 Compose SHA256을 지정한다. 각 파일은 기존 운영 설정을 사용하고 가중치 캐시는 보존한다.
2. 32자 이상의 임의 토큰을 비밀 파일에 생성하고 config 파일을 mode 600으로 제한한다. 운영 예시는 Tailscale 등 신뢰하는 사설 IP에 바인딩하며 공개 인터넷에는 노출하지 않는다.
3. 운영 `.env`에 `MODEL_MANAGER_URL=http://PRIVATE_IP:8002/v1`, 동일한 `MODEL_MANAGER_ALLOWED_IP`, config와 같은 `MODEL_MANAGER_TOKEN`을 설정한다. 문서/코드 모델 URL은 각각 실제 고정 모델 API를 가리킨다. 인증 토큰은 Git·로그·채팅에 출력하지 않는다.
4. 운영 갱신 승인 범위에서 아래 설치 명령과 backend 재생성을 수행한다. 기존 DB와 모델 캐시는 제거하지 않는다.

```bash
bash scripts/models/install-model-manager.sh /absolute/private/model-manager.json
systemctl --user status dev-agent-model-manager.service
journalctl --user -u dev-agent-model-manager.service --since '10 minutes ago'
```

설치기는 사용자 서비스의 자동 시작과 SSH 로그아웃 후 실행을 위한 linger를 설정한다. 이 운영 권한이 거부되면 우회하지 않고 승인/관리자 조치를 요청한다. 운영 clone·배포 버전은 [8080 운영 반영](spark-github.md#8080-운영-반영과-완료-보고)을 따른다. 관리기 소스가 변경되면 서비스도 다시 시작한다.

중단은 `systemctl --user disable --now dev-agent-model-manager.service`로 수행한다. 운영 `.env`의 관리기 설정을 제거하고 backend를 재생성하면 기존 직접 연결 모드가 된다. 이는 자동 외부 대체가 아니며 모델 프로세스나 캐시를 삭제하지 않는다.

### Docker 그룹이 반영되지 않은 사용자 서비스

SSH 로그인 계정에 Docker 그룹이 있어도 기존 사용자 서비스 관리자의 supplementary groups에는 반영되지 않을 수 있다. 실제 DGX에서는 `systemd-run --user --wait --pipe --collect --property=NoNewPrivileges=true /usr/bin/docker version`이 권한 거부됐고 기존 사용자 관리자에 Docker GID가 없었다. `id`의 계정 그룹만으로 서비스 권한을 판정하지 않는다.

이 경우 운영자 승인과 관리자 인증을 거쳐 [전용 시스템 서비스 예시](../../config/model-manager/system-service.example)를 저장소 밖에 구성할 수 있다. `User`·`Group`은 기존 운영자, `SupplementaryGroups`는 그 계정에 이미 부여된 Docker 그룹으로 설정한다. 실제 실행 UID는 운영자이며 root 프로세스로 모델 관리기를 실행하지 않는다. 비공개 token은 unit에 넣지 않고 config 파일에 유지한다. `NoNewPrivileges`·Docker socket 권한·SSH 검증을 약화해 우회하지 않는다.

unit의 실제 계정·그룹·절대 경로를 채운 뒤 설치 전에 `systemd-analyze verify /absolute/private/dev-agent-model-manager.service`로 검증한다. 승인된 관리자가 해당 unit 하나만 `/etc/systemd/system/dev-agent-model-manager.service`에 등록하고 `systemctl enable --now dev-agent-model-manager.service`로 활성화한다. 이 방식에서는 `systemctl status`·`is-enabled`·`journalctl -u`를 사용하며 `--user`를 붙이지 않는다. 사용자 linger에 의존하지 않으므로 이 작업에서만 추가한 실패 사용자 unit/linger는 원래 상태로 정리한다.

2026-11-12 운영은 사용자 승인 후 이 방식으로 등록했다. 실행 UID 1000·기존 Docker GID 988, active/enabled, SSH 종료 후 동작, 관리기의 인증 연결과 공개 `/api/model-runtime`의 automatic 모드를 확인했다. 2026-11-17 재확인에서도 재시작 횟수 0으로 실행 중이었다. 운영자가 최초 한 번 설치하는 단계이며 웹 사용자의 매 작업에는 관리자 인증이나 모델 교체가 필요하지 않다. 전체 호스트 재부팅은 별도 확인 사항이다.

## 경계와 실패 처리

- 관리 API는 인증된 `document` 또는 `code` 역할만 받는다. 고객 요구사항·소스·셸 명령·모델 경로를 받지 않는다. 승인된 Compose 해시가 바뀌면 모델 제어 전에 거부한다.
- 모델별 두 노드의 기존 Compose를 제어하며 readiness와 모델 ID를 확인한 후 준비 완료로 표시한다. health/목록 확인과 실제 생성 성공은 구분한다.
- 모델 기동 대기는 최대 450초다. 앱의 준비 대기 전체는 600초이며 실제 추론의 기존 90초(문서)/600초(코드) 한도는 유지한다. 인터뷰/초안 브라우저 대기는 750초, nginx read timeout은 780초로 준비 대기를 포함한다. 정상 상주 상태의 1분 인터뷰 목표는 유지하며 cold start는 수 분 걸릴 수 있다.
- 서로 다른 역할의 전환을 동시에 시작하지 않는다. 기존 전환과 동일한 요청은 같은 전환을 기다린다. 전환 중 새 역할 요청은 먼저 진행 중인 전환이 끝나기를 기다린다.
- 기동 실패 시 원래 역할의 복구를 시도한다. 복구 실패·관리기 재시작·시간 초과는 실패로 보존하며 잘못된 모델로 추론하거나 부분 결과를 성공으로 처리하지 않는다. 모델 준비는 생성/수정의 자동 재시도나 승인 대체가 아니다.
- 독립 검증 실행기는 모델 준비를 작업 수락 전에 수행한다. 준비 실패는 queued 상태를 보류하며 앱 검사·수정 시도 횟수를 소모하지 않는다. 기존 660초 모델 작업·15분 lease는 유지한다.
- 공개 `GET /api/model-runtime`은 역할과 상태만 제공하며 토큰·노드 경로·전환 명령을 노출하지 않는다.

## 확인

`bash tests/runners/test-interview.sh`의 기존 필수 CI에 `test_model_runtime.py`를 포함한다. 모형 Docker 제어기와 실제 로컬 HTTP로 역할 전환, 동일 역할 재사용, 중복·상충 요청, 인증·명령 입력 거부, 구성 변경 거부, 실패 복구·복구 실패·대기 한도·관리기 재시작과 추론 전 준비 경계를 검사한다. 실제 PostgreSQL에서 준비 실패가 검증 시도를 소모하지 않는지도 확인한다. 프런트엔드 Docker 검사는 준비·복구·실패가 생성 성공으로 표시되지 않는지 검사한다.

실제 두 DGX에서는 고객 정보를 쓰지 않는 합성 요청으로 문서→코드→문서의 자동 준비와 각 지정 모델의 실제 응답을 별도로 확인한다. CI 모형 검사 통과를 실제 GPU 전환이나 운영 자동 시작 성공으로 해석하지 않는다.

`bash tests/runners/test-model-lifecycle.sh`는 같은 필수 interview-runtime에서 실제 Docker Compose를 제어한다. 고정 Python 이미지가 준비된 Linux Docker 호스트에서 두 역할의 head/worker를 CPU HTTP 모형 컨테이너로 실행하여 문서→코드→동일 코드 재사용→문서 복귀, 정확한 모델 응답과 기동 시각을 확인한다. 네트워크 없는 생성 앱 검증과 별개이며 실제 DGX/GPU/NCCL 시험을 대체하지 않는다. 테스트 전용 Compose 프로젝트만 정리한다.
