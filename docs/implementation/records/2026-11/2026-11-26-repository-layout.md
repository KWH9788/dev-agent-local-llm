# 기능별 저장소 구조 정리

## 적용 결정

CORE-001~007의 기존 동작·버전·승인·실행 증거·모델 경계·수정 제한을 유지하는 경로 리팩터링이다. PURPOSE-001·DEV-001의 전체 기능 흐름을 기존 Docker 검사로 확인한다.

## 변경 내용

일반 원인은 기능 코드·실행 도구·검사·작업 기록이 평평하게 모여 역할을 찾기 어렵다는 것이다. 백엔드·화면은 기능별, 스크립트·검사는 실행 목적별, 구현 기록은 월별로 배치하고 안내 지도로 연결한다. 기존 Git/문서 검사 진입점과 핵심 결정 문서 경로는 유지한다.

모델 프롬프트·승인 기준·판정 알고리즘·사용자 책임은 바꾸지 않는다. 제품/검사 입력 사이 경계도 그대로 유지하며 평가 정답을 새 입력으로 전달하지 않는다. 재배치 전 정한 판별은 Docker 빌드, 기존 단위/DB·HTTP·브라우저·납품·모델 준비 회귀, Git 자동화 검사와 문서 링크 대조다. 새로운 모델 품질 개선은 주장하지 않는다.

134개 파일을 이동하고 import·CLI·Docker mount·CI·문서 링크를 갱신했다. 새 디렉터리로 대체된 .gitkeep 37개만 삭제한다. 과거 구현 기록·원본 증거·수동 진단 도구는 보존한다. 자세한 위치는 [안내 지도](../../../architecture/repository-map.md)를 따른다.

## 검증 결과

- `pwsh -NoProfile -File scripts/check-decisions.ps1`, `git diff --check`, 문서 상대 링크 대조와 Python·Bash 구문 확인: 종료 0.
- `pwsh -NoProfile -File scripts/test-team-workflow.ps1`: 기존 정상·차단 경로 모두 통과, 종료 0.
- `COMPOSE_PROJECT_NAME=foundation-test-layout HTTP_PORT=18181 bash scripts/tests/test-foundation.sh`: Docker 빌드·화면 함수 검사·서비스·DB 장애/복구·재생성 보존 통과, 종료 0.
- `bash scripts/tests/test-code-runner.sh`: 격리 실행·테스트와 변조/누락 거부 통과, 종료 0. macOS의 GNU 전용 `realpath -m`·`stat -c` 오류를 확인해 기존 다른 실행기의 Python 표준 라이브러리 방식으로 경로/권한 계산을 맞췄다. 조건과 기대 권한은 유지한다.
- `COMPOSE_PROJECT_NAME=interview-test-layout ... bash scripts/tests/test-interview.sh`: Docker 백엔드 단위/DB 148개 및 인터뷰·승인·생성 HTTP 검사 통과. 이후 개발 세션의 기존 Linux 호스트 제한에서 종료 1. 전체 연결은 Linux CI 결과로 확인한다. macOS를 위해 실행 환경 제한을 해제하지 않았다.
- `PYTHONPATH=backend/src python3 tests/e2e/models/model_lifecycle_docker.py`: 실제 CPU 컨테이너의 문서→코드→재사용→문서 전환과 HTTP 응답 통과, 종료 0. 지정 DGX 모델 품질 검사와 구분한다.
- `bash scripts/tests/test-model-lifecycle.sh`의 systemd 설치 검사: macOS에 `systemd-analyze`가 없어 종료 1. 이 검사는 Linux CI에서 다시 확인하며 검사를 생략하거나 기대 결과를 완화하지 않는다.

## 미완료 및 열린 질문

운영 8080 배포와 실제 DGX 추론 테스트는 이번 구조 변경의 실행 범위 밖이다. 기존 자연어 의미 판정 한계는 그대로 남는다.
