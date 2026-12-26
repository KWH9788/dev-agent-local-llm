# 최소 서비스 운영

FastAPI 상태 API, React 상태 화면, PostgreSQL의 Docker Compose 구성이다.
문서 모델 연결·대화 저장·인터뷰는 [인터뷰 운영](interview.md)을 참고한다.
요구사항 문서 편집·승인은 [문서 운영](requirements.md)을 참고한다. 생성 코드의 격리 실행과 독립 HTTP 검증은 각각 [코드 생성 운영](code-generation.md)·[검증 운영](verification.md)을 따른다.
동적 상황판 항목과 확인 범위는 [상황판 운영](dashboard.md)을 참고한다.

## 실행과 종료

저장소 루트에서 `.env.example`을 `.env`로 복사하고 POSTGRES_PASSWORD를 설정한다.
BIND_ADDRESS 기본값은 127.0.0.1이다. Spark 사설망 공개 시 장비의 Tailscale 주소를 지정한다.
로그인 기능이 없으므로 공개 인터넷에 노출하지 않는다. DB/API는 호스트 포트를 열지 않는다.

```bash
docker compose --env-file .env -f config/compose/compose.yaml config --quiet
docker compose --env-file .env -f config/compose/compose.yaml up -d --build --wait --wait-timeout 180
docker compose --env-file .env -f config/compose/compose.yaml ps
docker compose --env-file .env -f config/compose/compose.yaml logs --tail 100
docker compose --env-file .env -f config/compose/compose.yaml down
```

일상 종료에는 --volumes를 붙이지 않는다. 데이터는 프로젝트별 database 볼륨에 남는다.
.env 암호 변경만으로 기존 DB 계정 암호가 바뀌지 않는다.
clone/worktree마다 COMPOSE_PROJECT_NAME과 HTTP_PORT를 구분한다.
Docker 부팅 자동 시작과 unless-stopped 정책을 사용한다. 수동 중지/down 후에는 다시 up해야 한다.
healthcheck 실패만으로 재시작하지 않으며 프로세스 종료 시 재시작한다.
최초 10초는 같은 readiness 검사를 1초 간격으로 수행하고 이후에는 10초 간격으로 확인한다.
초기 실패는 grace 기간 동안 집계하지 않는다. `start_interval`을 지원하는 Docker 25+와 Compose 2.20.2+가 필요하다.
API는 요청마다 DB에 연결하여 DB 재시작 후 다음 요청에서 회복한다.
컨테이너별 로그는 10MB씩 최대 3개다.

운영 8080 갱신은 [배포 절차](spark-github.md#8080-운영-반영과-완료-보고)를 따른다. main 병합과 운영 배포를 구분하고 화면·API의 배포 버전까지 확인한다.

## 검사

Linux Docker 환경에서 `bash tests/runners/test-foundation.sh`를 실행한다.
전용 foundation-test* 프로젝트만 허용하며 종료 시 해당 프로젝트와 테스트 볼륨을 정리한다.
실제 DB 연결, 장애 응답의 비밀값 미노출, DB 중지 시 readiness 503/liveness 200,
DB 복구, 컨테이너 재생성 후 데이터 보존, 프런트엔드 HTTP 및 프록시를 확인한다.
호스트 재부팅·브라우저 렌더링은 별도 검증이다.
GitHub Actions foundation-runtime 및 최종 required-checks에 연결한다.

## 24시간 관찰

EVIDENCE_DIRECTORY에 새 절대 경로를 지정한다. 기존 경로는 이전 결과에 이어 기록한다.

```bash
export EVIDENCE_DIRECTORY=/absolute/path/to/new-observation
mkdir -p "$EVIDENCE_DIRECTORY"
docker compose --env-file .env -f config/compose/compose.yaml -f config/compose/observe.yaml up -d observer
cat "$EVIDENCE_DIRECTORY/summary.json"
```

60초마다 API·DB를 확인하고 86,400초 후 종료한다. summary.json과 observations.jsonl이 증거다.
오류 또는 130초 초과 관찰 공백은 실패다. 재부팅 시 관찰 컨테이너는 자동 복구되지 않으므로
같은 명령으로 재개하고 공백도 판정한다. running은 통과가 아니다.
GPU 부하 시험·외부 접속 보장·백업 검증은 포함하지 않는다.

## 버전

이미지는 다중 아키텍처 digest, Python 의존성은 backend/requirements.lock,
프런트엔드는 frontend/package-lock.json으로 고정한다. 잠금 파일은 컨테이너에서 생성한다.
2026-10-14 Spark 확인: ARM64, Ubuntu 24.04.5, Docker 29.6.2, Compose 5.2.0,
Python 3.12.15, Node 22.23.3, npm 10.9.9, PostgreSQL 17.11, nginx 1.30.5.
x86_64는 CI에서 별도 확인한다.

참조: [Docker 시작 순서](https://docs.docker.com/compose/how-tos/startup-order/),
[재시작 정책](https://docs.docker.com/engine/containers/start-containers-automatically/),
[FastAPI 컨테이너](https://fastapi.tiangolo.com/deployment/docker/).
