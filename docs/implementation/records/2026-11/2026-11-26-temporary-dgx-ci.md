# 임시 DGX CI 실행기

## 적용 결정

TEAM-003~005의 PR·필수 검사·자동 병합·정리와 CORE-001~007을 유지한다. 사용자 승인으로 GitHub 호스팅 사용 제한 동안 DGX 자체 실행기를 사용한다. 추가 확인에서 Windows PC 대신 DGX만 사용하며, Windows PowerShell 5.1 검증을 미검증으로 명시하고 Linux PowerShell 7에서 동일 기능 검사를 수행하는 임시 범위 변경을 승인했다.

## 변경 내용

일반 원인은 GitHub 계정 사용 제한으로 호스팅 작업이 시작되지 않는 것이다. 검사 제공자는 GitHub Actions로 유지하고 실행 장비만 저장소 변수로 전환한다. 테스트 삭제·가짜 성공 등록·보호 우회는 하지 않는다. Windows 환경의 검증까지 동등하다고 주장하지 않는다.

`CI_RUNNER_MODE=dgx`일 때 6개 필수 job을 저장소 전용 ARM64 자체 실행기로 보낸다. 실행기 한 개로 순차 처리한다. 각 기능의 기존 검사와 기대값은 유지하며 Windows 5.1 검사는 복구 후 다시 실행한다. 기본 모드는 기존 Windows·Ubuntu 호스팅이다.

DGX 모델 서비스와 운영 8080·DB는 수정하지 않는다. 별도 사용자 경로·작업 checkout·테스트 프로젝트/포트·CPU 모형 모델을 사용한다. 실행기 scope는 CPU 2개분·메모리 6GiB, 전용 BuildKit 컨테이너는 CPU 2개분·메모리 3GiB, Compose 테스트 서비스는 각각 CPU 1개분·메모리 1GiB로 제한한다. Docker 작업은 실행기 scope 밖이므로 이를 전체 합산 한도라고 표현하지 않는다. 기존 생성 앱·브라우저와 모형 모델의 개별 제한도 유지한다.

등록 토큰·실행기 자격정보는 Git·로그에 출력하지 않으며 기존 보호 검사 App은 기존 권한을 유지한다. 설치 바이너리는 공식 릴리스의 해시를 확인한다. 원래 linger 설정과 임시 실행기·빌더·변수의 식별자를 기록하고 복구 시 되돌린다.

독립 판별은 정확한 HEAD의 필수 검사 6개, 실제 Linux 전체 Docker 연결·오류 경로·자원 설정, 자동 병합과 기존 운영 서비스 상태 대조다. 평가·모델 입력이나 사용자 검사 작성 책임은 바꾸지 않는다.

## 검증 결과

- GitHub 실행기 등록 조회: ID 21, `dev-agent-dgx-temporary`, online/idle 확인. 등록 토큰은 로컬 파일로 저장하거나 출력하지 않았다.
- DGX `systemctl --user show dev-agent-ci-runner.scope`: ActiveState=active, CPUQuotaPerSecUSec=2s, MemoryMax=6442450944 확인.
- Runner 2.338.2, PowerShell 7.7.0, gh 2.106.0 공식 SHA256 일치와 실행 버전 확인.
- `CI_SERVICE_CPUS=1.0 CI_SERVICE_MEMORY=1g ... docker compose ... config --format json`의 모든 서비스 CPU 1.0·메모리 1073741824 확인, 종료 0.
- 문서 검사와 공백 검사 종료 0. PR의 실제 작업 수신·전체 필수 검사·병합 결과는 이 변경 커밋의 GitHub 검사와 최종 보고에서 확인한다.

첫 DGX CI `45757173544`에서 공백·보호·문서·기본 서비스 검사는 통과했다. 전체 연결 검사는 브라우저 검사 파일의 host UID 1000/mode 600과 image pwuser UID 1001 불일치로 실패했다. 사용자가 원인·방법·영향을 확인하고 같은 일반 사용자 UID로 실행하는 수정안을 승인했다. 검사 파일 공개 권한과 읽기 전용 마운트는 유지하며 HOME=/tmp·CPU 1개분·메모리 1GiB·pids 256 제한을 적용한다. 재배치 후 남은 브라우저 판별 도구의 PYTHONPATH도 실제 tests 패키지 위치에 맞춘다. 실제 DGX의 mode 600 검사 파일과 Chromium에서 기존 UID 실패→승인한 UID 성공을 재현했고 종료 0을 확인했다.

후속 CI `45758539746`에서는 브라우저 판별 17개·요청 분류/수정·직접 확인·ZIP·재기동을 포함한 전체 연결과 격리 실행기, systemd 구문 검사가 통과했다. 마지막 CPU 모형 모델 검사는 job 전역 `COMPOSE_PROJECT_NAME`이 fixture의 `--env-file` 프로젝트 이름보다 우선하여 노드가 한 프로젝트로 합쳐지는 충돌을 검출했다. 해당 독립 검사 시작 시 이 환경 변수만 해제해 fixture가 정한 노드별 프로젝트 이름을 사용한다. 기대 결과·준비 시간 한도·기존 모델 관리 로직은 유지한다. DGX에서 이 환경 변수만 해제한 독립 재검사로 문서→코드→코드 재사용→문서의 실제 CPU Docker 전환·HTTP 응답·정리를 확인했고 종료 0이었다.

## 미완료 및 열린 질문

계정 제한에서도 자체 실행기가 작업을 수신하는 것은 첫 CI에서 확인했다. UID 수정 후 전체 통과는 후속 CI에서 확인한다. Windows PowerShell 5.1과 지정 DGX 추론의 품질 검사는 이번 임시 모드에서 미검증이다. 임시 실행기는 한도 복구 후 hosted CI 성공 확인과 함께 제거한다.
