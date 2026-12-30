# Infra 작업 지침

Docker Compose(`config/compose/`), QA/브라우저 이미지(`config/qa/`, `config/browser/`), 호스트 모델 관리기(`config/model-manager/`)를 관리한다.

## 핵심 경계

- **데이터 보존**: 일상 재시작·종료에 `--volumes`를 붙이지 않는다. 비밀값과 개인키는 저장소에 넣지 않고 `.env.example`로 변수명만 안내한다.
- **권한 분리**: Docker 소켓·SSH 키는 백엔드 컨테이너와 생성 앱에 전달하지 않는다. 모델 관리기는 운영자 계정(비-root) 상시 서비스로만 실행한다.
- **실행 격리·로컬 추론**: 생성 앱 컨테이너는 외부 네트워크를 차단하고, 모델 서빙 실패를 외부 AI 대체로 숨기지 않는다(`CORE-005`).
- **아키텍처 구분**: `docker compose config` 문법 통과만으로 ARM64·GPU·분산 추론 성공을 판정하지 않는다.

## 검증 명령

- 최소 서비스·DB 영속성: `bash tests/runners/test-foundation.sh`
- 모델 전환(CPU 모형) · 미리보기 DNS: `bash tests/runners/test-model-lifecycle.sh` · `bash tests/runners/test-preview-dns.sh`
- 상세 운영: [models-and-dgx.md](../docs/operations/models-and-dgx.md) · [runtime-and-testing.md](../docs/operations/runtime-and-testing.md)
