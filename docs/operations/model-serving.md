# DGX 문서 모델 서버

CORE-005를 위한 두 DGX의 모델 서버 구성이다. 2026-10-15 두 노드 실제 추론을 확인했다.
제품의 인터뷰·승인 기능은 이 서버 구성에 포함하지 않는다.

## 고정 구성

- 모델: `Qwen/Qwen3.6-35B-A3B`, BF16 원본, 리비전 `995ad96eacd98c81ed38be0c5b274b04031597b0`.
- 이미지: vLLM 0.28.0 ARM64, digest는 `config/compose/model.yaml`에 고정한다.
- 컨테이너 실측: PyTorch 2.13.0+cu130, CUDA 13.0.
- 두 노드 tensor parallel 2, multiprocessing, 동시 요청 1개, 문맥 131072 토큰.
- 텍스트 전용으로 비전 인코더를 로드하지 않는다. 양자화 모델을 사용하지 않는다.
- Docker CDI로 GPU, `/dev/infiniband`로 RDMA 장치를 전달한다. privileged는 사용하지 않는다.
- 호스트 네트워크를 사용하므로 신뢰하는 직결망에서만 분산 통신한다.
  API는 지정한 사설 주소에 바인딩한다. 공개 인터넷 노출 구성은 아니다.
- 캐시는 전용 `dev-agent-model-cache` 볼륨이다. 추론 시 읽기 전용 마운트 및
  `HF_HUB_OFFLINE=1`을 사용한다. 이 설정만으로 네트워크 수준 외부 접근 차단을 보장하지 않는다.
- 기본 서비스 Compose와 별도 프로젝트로 관리한다. 기존 DB·웹 서비스는 유지한다.

## 준비

양쪽 장비의 SSH, Docker 그룹 권한, GPU CDI 등록을 먼저 확인한다.
`config/compose/model.env.example`을 Git 밖의 환경 파일로 복사해 장비별 값을 설정한다.
head는 rank 0과 `--api-server-count=1`, worker는 rank 1과 `--headless`를 사용한다.
주소와 인터페이스는 실제 장비 설정을 사용하며 예제 값을 그대로 신뢰하지 않는다.

모델 다운로드, GPU 연산, 두 노드 통신, 모델 추론 성공은 각각 다른 검사이다.
완료되지 않은 다운로드나 설정 문법 통과만으로 서버 실행 성공을 판정하지 않는다.

## 검사 도구

`scripts/models/verify-model-cache.py`는 고정 snapshot의 가중치 인덱스를 읽고
모든 shard의 크기·SHA-256 목록을 출력한다. 두 장비의 결과를 비교한다.
파일 개수나 디스크 사용량만으로 복사 완료를 판정하지 않는다.

`scripts/models/probe-model-cluster.py`는 고정 vLLM 컨테이너 안에서 양쪽 rank를 함께 실행한다.
NCCL all-reduce의 결과가 양쪽에서 3이어야 한다. 포트 29501은 이 검사 전용이다.
실제 서버의 master 포트는 29500, API 포트는 8000이다.

`tests/runners/test-model-server.py <base_url>`은 컨테이너에서 실행한다.
health, 지정 모델 목록, 실제 생성 응답 READY, 토큰 사용량, 미등록 모델의 404를 확인한다.
고객 요구사항이나 고객 코드를 시험 입력으로 사용하지 않는다.
이 검사는 인터뷰 품질, 1분 응답 목표, 외부 AI 차단 정책 전체를 증명하지 않는다.

## 현재 실행과 운영

첫 서버는 `http://100.120.80.79:8000/v1`, 모델 이름은 `Qwen/Qwen3.6-35B-A3B`이다.
Tailscale에서 접근하며 인증 기능은 아직 추가하지 않았다. 신뢰하는 사용자만 접근하도록
망 접근 권한을 유지한다. 코드 모델·임베딩 모델은 아직 서빙하지 않는다.

현재 검증 폴더는 양쪽 `/home/data/dev-agent-model-validation`이다.
head는 `head.env`, worker는 `worker.env`를 사용한다. 해당 장비 폴더에서 실행한다.

```bash
# head에서 실행
docker compose --env-file head.env -f model.yaml up -d
docker compose --env-file head.env -f model.yaml logs --tail 100
docker compose --env-file head.env -f model.yaml ps
# worker에서는 head.env를 worker.env로 바꾼다.
docker compose --env-file head.env -f model.yaml down
```

실제 검증에서는 head와 worker를 연속 시작했다. 중지할 때 양쪽에서 down한다.
모델 캐시는 external 볼륨으로 보존한다. 재부팅 자동 복구는 구성·검증하지 않았으므로
재부팅 후 양쪽 up과 API 검사를 다시 실행한다. 현재 restart 정책은 없다.

API 검사 명령(첫 DGX):

```bash
docker run --rm --network host \
  -v /home/data/dev-agent-model-validation:/probe:ro \
  --entrypoint python3 \
  vllm/vllm-openai@sha256:2a7cde230b59f3ce6cab33dd245ba6bee41aa87b38c9fe84f966ff24016813ce \
  /probe/test-model-server.py http://100.120.80.79:8000
```

초기 검사 17.165초에 READY, 생성 2토큰, 미등록 모델 404를 확인했다.
이는 짧은 테스트 전체 시간이며 일반적인 응답 속도 보장이 아니다.
Windows PC에서도 모델 조회와 실제 생성 응답을 확인했다.
두 노드의 NCCL은 NET/IB를 사용했고 GDR 0이었다. GPUDirect 성공으로 해석하지 않는다.

## 확인한 출처

- [Qwen 공식 모델](https://huggingface.co/Qwen/Qwen3.6-35B-A3B): 식별자와 vLLM 지원.
- [NVIDIA DGX 두 노드 서빙](https://build.nvidia.com/spark/vllm/multi-node): 장비와 컨테이너 실행 방식.
- [vLLM 분산 실행](https://docs.vllm.ai/en/stable/serving/parallelism_scaling/): multiprocessing의 두 노드 구성과 사설망 요구.
- [NVIDIA CDI](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/cdi-support.html): 컨테이너 GPU 장치 전달.

공식 문서와 실제 이미지 도움말·장비 실행 결과를 함께 확인한다.
