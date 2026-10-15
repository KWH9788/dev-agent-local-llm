# DGX 문서 모델 서버 준비

## 적용 결정

- CORE-005: 지정 문서 모델의 BF16 원본을 보유 DGX에서 실행한다.
  모델 식별자·리비전·컨테이너 digest를 고정하고 외부 AI 대체를 추가하지 않는다.
- CORE-001~004, CORE-006~007의 제품 워크플로는 이번 인프라 작업에서 구현하지 않는다.

## 변경 내용

- 두 DGX의 SSH·직결망·GPU·Docker 상태를 조회했다.
- 사용자 승인 및 직접 sudo 실행으로 두 번째 DGX의 data 계정에 Docker 그룹을 추가했다.
  새 SSH 연결에서 그룹과 Docker 접근을 재확인했다.
- `infra/compose/model.yaml`, 장비별 환경 예제와 운영 문서를 준비했다.
- 실제 GPU 통신을 확인하는 NCCL probe와 실제 모델 API 검사 스크립트를 추가했다.
- 모델은 `Qwen/Qwen3.6-35B-A3B`, 리비전 `995ad96eacd98c81ed38be0c5b274b04031597b0`.
  HF 공식 API의 BF16 메타데이터와 공식 모델 카드를 교차 확인했다.
- vLLM 0.28.0 ARM64 이미지는 manifest digest로 고정했다.
  Docker CDI를 사용하며 기존 Docker 서비스 재설정이나 privileged 모드는 사용하지 않는다.
- 기존 서비스 소스와 분리한 `/home/data/dev-agent-model-validation`에서 검증한다.

## 검증 결과

- 두 직결망 ping 각 3회: 응답 3회, 손실 0%.
- 양쪽 GPU: NVIDIA GB10, 드라이버 580.178.04. Docker 29.6.2 확인.
- 두 번째 DGX `id`, `docker version`, `docker ps`: 종료 코드 0, docker 그룹 적용.
- 첫 DGX 기존 Python 이미지에서 CDI GPU 조회: 종료 코드 0, NVIDIA GB10 확인.
- 두 번째 DGX 고정 vLLM 이미지의 실제 CUDA 연산: 종료 코드 0.
  PyTorch 2.13.0+cu130, CUDA 13.0, vLLM 0.28.0, 8개 원소 덧셈의 합 16.0.
- 양쪽 `docker compose --env-file model.env.example -f model.yaml config --quiet`: 종료 코드 0.
- 첫 DGX에서도 동일 이미지의 CUDA 연산 종료 코드 0, 합 16.0 확인.
- 두 노드 NCCL 검사: 양쪽 컨테이너 종료 코드 0,
  `PASS rank=0 world_size=2 sum=3.0`, `PASS rank=1 world_size=2 sum=3.0`.
  통신 로그는 `NET/IB/0`, `NET/IB/1`, GDR 0이다. GPUDirect RDMA 성공을 주장하지 않는다.
- 모델 다운로드는 CDN 요청 오류로 종료 코드 1이었다. 저장소와 CDN의 HTTP 200을
  재확인하고 같은 다운로드 컨테이너를 재시작했다. 캐시는 보존했다.
- 동일 컨테이너 재시작 후 공식 모델 40개 파일 다운로드 종료 코드 0.
  고정 리비전 snapshot 경로를 확인했고 첫 DGX로 직결망 복사 중이다.
- 검사 스크립트 2개를 고정 이미지 안에서 AST 파싱: 종료 코드 0.
- 직결망 캐시 복사 종료 코드 0. 26개 가중치 파일 SHA-256 목록의 cmp 종료 코드 0.
- 두 노드 서버에서 world size 2, TP rank 0/1 확인. head 모델 로딩 32.43 GiB.
- `test-model-server.py http://100.120.80.79:8000`: 종료 코드 0.
  READY 응답, 생성 2토큰, 미등록 모델 HTTP 404, 전체 검사 17.165초.
- Windows PC에서 `/v1/models` 조회 및 실제 생성 요청 종료 코드 0.
  모델 Qwen/Qwen3.6-35B-A3B, 응답 READY., finish_reason stop, 생성 3토큰.

## 미완료 및 열린 질문

- 문서 모델의 분산 추론과 PC 접근은 확인했다. 장기 운영 검증은 남아 있다.
- GPU 실기 검사는 DGX에서 수동 실행했다. GitHub 호스팅 CI에 두 DGX 실행 환경이
  연결되지 않아 해당 검사를 필수 CI로 자동화하지 못했다. 문서 CI를 추론 검증으로 보지 않는다.
- 코드 모델과 임베딩 모델은 이번 첫 문서 모델 서버 검증에 포함하지 않았다.
- 재부팅 복구, 지속 운영, 인터뷰 품질 및 장시간 성능은 미검증이다.
- 구성 문법 검사는 GPU 및 추론 동작의 증거를 대체하지 않는다.
