# 로컬 모델 서빙 · 자동 준비 운영 (DGX)

[CORE-005](../planning/core-decisions.md#core-005--로컬-추론과-지정-모델)에 따라 모든 AI 추론은 보유 장비(DGX)에서 수행하며, 고객 입력으로 모델이나 주소를 변경하거나 실패 시 외부 AI로 대체하지 않는다.

## 1. 역할별 모델 배정과 경계

- 운영 설정에서 역할별(`document`, `code`, `verification`) 배포 모델 ID와 사설망 URL을 지정한다.
- 기본값: 문서 `Qwen/Qwen3.6-35B-A3B` (BF16), 코드·검증 `Qwen3-Coder-30B-A3B`, 임베딩 `nomic-embed-text`.
- 역할별 모델 교체는 핵심 결정 변경 없이 운영 설정과 실측 검증으로 수행한다.

## 2. 두 노드 DGX vLLM 서빙

- 이미지: `config/compose/model.yaml`에 vLLM ARM64 digest 고정, `tensor-parallel-size 2`, `HF_HUB_OFFLINE=1`, 캐시 볼륨 `dev-agent-model-cache`(읽기 전용 마운트).
- GPU는 Docker CDI, RDMA는 `/dev/infiniband`로 전달하며 `privileged`는 사용하지 않는다.
- 환경 파일은 `config/compose/model.env.example`을 저장소 밖(`/home/data/dev-agent-model-validation/{head,worker}.env`)에 복사해 사용한다.

```bash
# head(rank 0) / worker(rank 1) 각각 실행 및 중지 (모델 캐시 볼륨 보존)
docker compose --env-file head.env -f model.yaml up -d
docker compose --env-file head.env -f model.yaml logs --tail 100
docker compose --env-file head.env -f model.yaml down
```

### 진단 및 검증 도구

- 가중치 캐시 해시 대조: `scripts/models/verify-model-cache.py`
- 두 노드 NCCL all-reduce 확인(포트 29501): `scripts/models/probe-model-cluster.py`
- 추론 API 확인 (health · 지정 모델 · `READY` 생성 · 미등록 모델 404):

```bash
docker run --rm --network host \
  -v /home/data/dev-agent-model-validation:/probe:ro \
  --entrypoint python3 \
  vllm/vllm-openai@sha256:2a7cde230b59f3ce6cab33dd245ba6bee41aa87b38c9fe84f966ff24016813ce \
  /probe/test-model-server.py http://100.120.80.79:8000
```

## 3. 작업별 모델 자동 준비 (Model Manager)

호스트 운영자 계정으로 실행되는 상시 서비스(`src/backend/dev_agent/platform/models/model_manager.py`)가 `document` / `code` 역할 전환을 자동화한다. 백엔드 컨테이너와 생성 앱에는 Docker 소켓·SSH 키를 전달하지 않는다.

### 최초 설치 (운영 호스트)

1. `config/model-manager/config.example.json`을 저장소 밖 비공개 경로(mode `600`)에 복사하고 모델별 Compose 경로·SHA256·worker SSH 대상을 지정한다.
2. 32자 이상 임의 토큰을 생성해 config와 운영 `.env`(`MODEL_MANAGER_URL`, `MODEL_MANAGER_ALLOWED_IP`, `MODEL_MANAGER_TOKEN`)에 일치시킨다. 토큰은 Git·로그·채팅에 출력하지 않는다.
3. 설치 실행:

```bash
bash scripts/models/install-model-manager.sh /absolute/private/model-manager.json
systemctl --user status dev-agent-model-manager.service
```

- **Docker 그룹 미반영 환경**: 사용자 systemd 세션에 Docker GID가 없으면 관리자 승인 하에 `config/model-manager/system-service.example`을 `/etc/systemd/system/dev-agent-model-manager.service`로 등록한다(`User`/`Group`은 운영자 계정, `SupplementaryGroups=docker`, `systemd-analyze verify` 사전 확인, root 실행 금지).
- **중단**: `systemctl disable --now dev-agent-model-manager.service` (또는 `--user`). 모델 캐시는 삭제하지 않는다.

### 타임아웃 · 실패 경계

- 관리 API는 인증된 `document` / `code` 역할만 허용하며 승인된 Compose 해시 불일치 시 거부한다.
- 대기 한도: 모델 기동 450초, 앱 준비 전체 600초, 추론 90초(문서)/600초(코드), 브라우저 750초, nginx 780초.
- 전환 실패 시 원래 역할 복구를 시도하며 실패를 숨기거나 검증 재시도 횟수(CORE-007)를 소모하지 않는다.
- 공개 `GET /api/model-runtime`은 역할·상태만 반환하며 토큰·경로·명령을 노출하지 않는다.
