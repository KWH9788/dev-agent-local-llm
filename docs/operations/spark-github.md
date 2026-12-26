# 팀 개발 / GitHub / Spark 실행

- 저장소: https://github.com/KWH9788/dev-agent-local-llm (비공개)
- 기본 브랜치: `main`
- 데스크톱: `C:\Users\김우현\Documents\ChatGPT\dev-agent-local-llm`
- Spark: `data@100.120.80.79:/home/data/dev-agent-local-llm`
- 결정: [TEAM-001~005](../planning/team-github-decisions.md)

## 두 사람의 작업 원칙

각자 별도 clone에서 주로 Codex를 사용한다. 한 작업은 한 `codex/<작업명>` 브랜치와 한 PR로 관리한다. 동시에 같은 폴더를 편집하지 않는다. 같은 PC에서 병렬 작업할 때는 저장소 밖 작업 공간 루트에 별도 worktree를 사용한다. 역할별 경로 소유 경계와 초기화 절차는 [워크트리 작업 공간 운영](worktree-workspace.md)을 따른다. 이름 충돌 시 작업자 식별자나 짧은 접미사를 붙인다.

작업 지시는 커밋·푸시·PR 생성과 검사 통과 후 자동 병합까지 포함한다. 사용자가 로컬 작업만 요청하면 그 범위를 따른다. 핵심 결정 변경 확인과 제품 납품 승인은 계속 별도로 필요하다.

## 작업 시작

Windows PowerShell 5.1 또는 PowerShell 7, Git, 인증된 GitHub CLI가 필요하다. `gh auth login`은 각자 본인 계정으로 완료한다. 토큰은 저장소에 넣지 않는다.

```powershell
git status --short
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/team-workflow.ps1 -Action Start -Name feature-name
```

macOS·Linux의 PowerShell 7 실행 파일은 `pwsh`다. 이 환경에서는 아래처럼 같은 스크립트를 실행하며, 이 문서의 `powershell` 명령도 `pwsh`로 바꿔 사용한다. Publish와 테스트는 현재 실행 중인 PowerShell을 재사용하므로 별칭이나 전역 실행 파일을 추가하지 않는다.

```bash
pwsh -NoProfile -File scripts/team-workflow.ps1 -Action Start -Name feature-name
pwsh -NoProfile -File scripts/check-decisions.ps1
pwsh -NoProfile -File scripts/test-team-workflow.ps1
# 검토·명시적 stage 후 저장소 밖 UTF-8 본문 파일로 게시
pwsh -NoProfile -File scripts/team-workflow.ps1 -Action Publish -Title "변경 목적" -BodyFile /tmp/task-pr.md
# 실제 병합과 필수 검사 성공 확인 후 실행. 123은 해당 PR 번호로 바꾼다.
pwsh -NoProfile -File scripts/team-workflow.ps1 -Action Complete -PullRequest 123
```

샌드박스의 `.git/FETCH_HEAD` 쓰기 제한은 PowerShell 호환성 문제와 별개다. 같은 승인된 스크립트의 필요한 권한만 요청하며 `.git` 보호를 해제하거나 직접 main에 반영하지 않는다. 샌드박스에서 `gh auth status`가 실패하면 승인된 실행 환경에서 같은 명령으로 확인한 뒤 인증 재설정 필요 여부를 판단한다. 토큰을 출력하거나 저장소에 기록하지 않는다.

변경이 남아 있으면 Start는 멈춘다. 기존 작업을 확인하여 해당 브랜치에서 계속하거나 별도 checkout을 사용한다. 자동 stash, reset, 변경 폐기는 하지 않는다. 새 브랜치는 최신 `origin/main`에서 생성하며 기존 로컬·원격 이름을 재사용하지 않는다.

## 작업 완료와 PR

먼저 적용 결정과 작업 기록, 필요한 기능 테스트를 작성한다. 변경 파일을 검토한 뒤 작업 파일만 명시적으로 stage한다. 무차별 `git add .`는 사용하지 않는다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-decisions.ps1
git diff --check
git add -- path/to/task-file
git diff --cached
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/team-workflow.ps1 -Action Publish -Title "변경 목적" -BodyFile "$env:TEMP\task-pr.md"
```

본문은 실제 문제·결과·관련 결정·검증·한계를 담은 UTF-8 파일로 먼저 작성한다. Publish는 미선택 파일이 남으면 중단한다. 명시적으로 stage한 변경을 검사하고 커밋하며, 기존 커밋만 있는 재실행도 지원한다. branch push 후 PR을 만들거나 갱신하고, 해당 커밋의 `main-protection` CI 성공을 확인한 뒤 squash 자동 병합을 요청한다. `--admin`으로 우회하지 않는다.

협업자는 자신의 Write 계정으로 실행한다. 로컬에서는 관리자 권한이 필요한 보호 API 대신 체크 결과를 조회한다. `wait-protection-check.ps1`은 최대 10분 동안 5초 간격으로 기다리며 정확한 HEAD SHA, 검사 이름과 GitHub Actions 앱 ID 15368을 확인한다. 최신 결과가 실패·취소·건너뜀인 경우 중단하며, 누락·대기 상태가 시간 내 끝나지 않으면 CI를 확인하고 Publish를 다시 실행한다. 이전 커밋 또는 이전 실행의 성공을 재사용하지 않는다.

GitHub 설정:
- PR을 통해서만 main에 반영, 관리자에도 보호 적용. 리뷰 승인 인원은 0명.
- 최신 main 반영 필수. 강제 푸시 및 main 삭제 금지.
- GitHub Actions의 `decision-structure`, `whitespace`, `foundation-runtime`, `interview-runtime`, `main-protection`, `required-checks` 필수.
- 선행 검사 모두의 성공만 최종 `required-checks`에서 허용. 실패·취소·건너뜀·미실행은 병합 불가.
- 자동 병합 허용, squash 방식 사용, 병합 후 원격 작업 브랜치 자동 삭제.

필수 워크플로에는 경로 필터를 두지 않는다. 기능 구현 시 해당 테스트 job을 만들고 최종 gate의 needs와 성공 조건, GitHub 필수 검사에 함께 추가한다. 테스트가 없는 기능은 문서 검사만으로 검증 완료 처리하지 않는다.

## 병합 확인과 정리

```powershell
gh pr checks <번호> --required
gh pr view <번호> --json state,mergeStateStatus,url
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/team-workflow.ps1 -Action Complete -PullRequest <번호>
```

Codex는 검사와 병합을 확인한 뒤 Complete까지 수행한다. 자동 병합 예약은 완료가 아니다. 세션 종료 시 대기 중인 PR을 보고하고 다음 세션에서 재개한다. 서버 병합과 원격 삭제는 예약 후 진행되지만 로컬 삭제에는 실행 중인 Codex 또는 Complete 호출이 필요하다.

Complete는 작업 트리가 깨끗하고 PR이 같은 저장소·main 대상이며 현재 작업 브랜치와 HEAD가 병합된 PR에 정확히 일치하는지 검사한다. 병합 커밋이 origin/main에 있는지 확인하고 원격 브랜치가 남았으면 동일 SHA에 대한 lease 조건으로 삭제한다. 연결된 worktree에서는 다른 worktree의 `main` 점유를 건드리지 않고 `origin/main`에 detach한 뒤 병합된 로컬 브랜치를 삭제하며, 기본 클론에서는 `main`을 fast-forward 갱신한 뒤 로컬 작업 브랜치를 삭제한다. squash는 원래 작업 커밋이 main의 조상이 아니므로 이 증거 확인 후에만 로컬 `branch -D`를 사용한다. 추가 커밋, 미병합 PR, 변경 파일은 보존한다.

main이 앞선 경우 작업 브랜치에서 `git fetch origin main`, `git merge origin/main` 후 검사·Publish를 반복한다. 충돌은 기존 요구사항에 맞게 해결하고 불명확하면 보고한다. CORE-007의 자동 수정 횟수 제한은 제품 내부 에이전트에 적용하며 이 Git 운영 절차에는 적용하지 않는다.

## 보호 설정 관리

`main-protection` CI는 전용 비공개 GitHub App의 `Administration: read` 설치 토큰으로 보호 API를 조회한다. App은 이 저장소에만 설치하며 필수 `Metadata: read` 외 다른 권한은 부여하지 않는다. 관리자 보호·최신 main 요구·PR 요구·강제 푸시 및 삭제 금지와 필수 검사 6개를 모두 확인한다. App 오류나 설정 누락도 실패로 처리하며 최종 required-checks에 연결한다.

저장소 Actions 변수 `PROTECTION_APP_ID`와 비밀값 `PROTECTION_APP_PRIVATE_KEY`가 필요하다. 개인키는 Git·PR 본문·채팅·로그에 기록하지 않는다. 고정 커밋의 공식 `actions/create-github-app-token` v2가 현재 저장소에 한정된 읽기 토큰을 생성하고 작업 종료 시 폐기한다. App 키는 CI 비밀값으로 보관하고 협업자 PC에 배포하지 않는다. 저장소 워크플로를 변경할 수 있는 사람은 CI 비밀값을 사용하는 코드를 작성할 수 있으므로 이 App의 권한을 쓰기로 확장하지 않는다. 키 교체 시 새 키로 비밀값을 갱신하고 실서버 검사를 확인한 뒤 이전 키를 폐기한다.

외부 fork PR에는 비밀값이 제공되지 않아 이 검사가 실패할 수 있다. 현재 팀은 같은 저장소의 작업 브랜치를 사용한다. 이를 해결하려고 `pull_request_target`에서 외부 PR 코드를 실행하거나 실패를 건너뛰지 않는다.

이미 작업 중인 협업자는 자신의 변경을 보존하고 최신 `origin/main`을 작업 브랜치에 merge한 뒤 기존 Publish 절차를 사용한다. 병합된 PR #14의 작업자는 자신의 clone에서 해당 PR과 HEAD가 일치하는지 확인한 후 Complete를 실행하고 다음 작업을 시작한다.

설정 원본은 [.github/main-protection.json](../../.github/main-protection.json)이다. 관리자만 기존 설정을 확인하고 승인된 범위로 적용한다. 재적용은 기존 보호 설정을 대체하므로 새로운 필수 검사 등 현재 설정을 먼저 파일에 반영한다.

```powershell
gh api repos/KWH9788/dev-agent-local-llm/branches/main/protection
gh api --method PUT repos/KWH9788/dev-agent-local-llm/branches/main/protection --input .github/main-protection.json
gh api --method PATCH repos/KWH9788/dev-agent-local-llm -F allow_auto_merge=true -F delete_branch_on_merge=true -F allow_squash_merge=true
```

권한·요금제·네트워크 실패 시 자동 병합을 우회하지 않고 PR과 브랜치를 남겨 보고한다. 필수 검사 설정은 관리자 변경으로 약화할 수 있으므로 변경 시 실제 서버 설정도 확인한다.

## Spark 실행

PR 병합 후 Spark에서:

```bash
cd /home/data/dev-agent-local-llm
git status --short
git pull --ff-only origin main
```

저장이나 push만으로 Spark에 자동 반영되지는 않는다. 이전 Mutagen 세션과 자동 시작은 해제했다. 최소 서비스 실행 명령은 [운영 문서](foundation.md)를 따른다. Spark의 읽기 전용 deploy key `/home/data/.ssh/dev-agent-github`는 push에 사용하지 않으며 개인키는 저장소에 넣지 않는다. Spark에서 소스를 수정하지 않는다.

## 확인한 환경과 검사

2026-10-08: Git 2.51.2.windows.1, GitHub CLI 2.92.0, PowerShell 7.6.5에서 운영 명령을 확인했다. 스크립트 동작 테스트는 Windows PowerShell에서도 실행한다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test-team-workflow.ps1
```

이 테스트는 임시 로컬 Git 저장소와 GitHub 조회 모의 응답을 사용한다. 실제 GitHub 보호와 Actions 결과는 PR에서 별도로 확인한다.

권한·폴더 보호·실행 환경 오류로 막히면 원인과 대체 방법을 설명하고 사용자 승인 후 진행한다. Git 패치나 샌드박스 밖 실행도 자동 전환하지 않는다. 사용자가 허용한 실행 파일과 승인 범위만 사용하며 폴더 보호 전체를 끄지 않는다.

참고: [GitHub 보호 브랜치](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches), [자동 병합](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-auto-merge-for-pull-requests-in-your-repository).

## 8080 운영 반영과 완료 보고

PR 병합은 8080 배포와 별개다. 사용자에게 제품 변경 완료를 보고할 때 PR 버전과 8080 배포 버전·확인 결과를 함께 남긴다. 운영 반영이 요청 범위에 포함되면 검증된 main을 배포하고 실제 사이트를 확인하기 전까지 운영 반영 완료로 보고하지 않는다. 미배포라면 이유와 남은 단계를 명시한다. 테스트 인스턴스의 성공을 8080의 성공으로 대신하지 않는다.

사용자가 승인한 운영 갱신은 깨끗한 main clone에서 실행한다. 정확한 대상 커밋의 필수 CI 6개와 실제 병합을 먼저 확인하고, 비밀값·백업은 저장소 밖 비공개 경로에 둔다.

```bash
cd /home/data/dev-agent-local-llm
git fetch origin main
release_sha=$(git rev-parse origin/main)
# 최초 도입: 운영 clone에 새 스크립트가 없으면 병합된 소스에서 읽는다.
release_script=$(mktemp)
git show "$release_sha:scripts/runtime/deploy-service.sh" > "$release_script"
bash "$release_script" "$release_sha" /home/data/dev-agent-deployments/NEW_RELEASE_DIRECTORY
rm "$release_script"
```

`NEW_RELEASE_DIRECTORY`는 실행마다 새 이름으로 바꾼다. 기존 디렉터리 재사용은 거부한다. 스크립트는 운영 main의 fast-forward 가능 여부, 작업 중인 대화·생성·검증 유무를 확인한다. `.env`·DB dump·이전 이미지 ID를 보관하고 DB dump 목차와 해시를 확인한 뒤 앱만 빌드·재생성한다. DB 컨테이너·볼륨은 교체/삭제하지 않는다. DB 덤프 생성은 복원 성공 검증과 구분한다.

`APP_REVISION`은 backend/frontend 빌드에 전달하고 `.env`에도 보존한다. `/api/status`의 `api.revision`과 `/revision.txt`, 상황판의 화면·API 버전이 같은 커밋인지 확인한다. 기존 프로젝트·대화·문서·승인·생성 데이터의 행 수·내용 해시도 비교한다. 동시 사용자 쓰기가 있었다면 차이를 조사하고 단순 배포 성공으로 기록하지 않는다. 브라우저에서 `/status`, `/projects`와 기존 프로젝트를 열어 필요한 새 기능이 표시되는지도 확인한다. 기존 대화에 검사용 입력을 보내거나 실제 모델 작업을 임의 시작하지 않는다.

운영 `.env`의 모델 URL은 실제 지정 장비 설정을 유지한다. 코드 모델이 중지된 상태에서는 최신 화면 배포와 코드 추론 준비를 구분한다. 이 앱 배포 명령은 DGX 모델 전환·가중치 변경 명령을 실행하지 않는다.

실패 시 자동으로 DB를 초기화하거나 덤프를 덮어 복원하지 않는다. 비공개 증거와 로그를 보존하고 원인을 확인한다. 이전 backend/frontend 이미지는 `dev-agent-rollback-SERVICE:PREVIOUS_SHA` 태그와 `SERVICE.image`로 보존된다. 호환성을 확인한 기존 이미지 override로 앱을 되돌릴 수 있다. DB schema 변경이 있으면 이전 앱과의 호환성을 먼저 확인하며 DB 복원은 별도 영향 검토 없이 실행하지 않는다. 다음 배포는 이전 실패 상태·clone 버전·실행 이미지를 확인한 뒤 진행한다.

## 사용 한도 동안의 임시 DGX CI

2026-11-26 사용자 승인. `CI_RUNNER_MODE=dgx` 저장소 변수가 있으면 6개 필수 job을 `self-hosted`, `Linux`, `ARM64`, `dev-agent-ci-dgx` 라벨의 저장소 전용 실행기 한 개에서 순차 실행한다. 변수 삭제 시 기존 Windows·Ubuntu 호스팅 경로로 돌아간다. GitHub Actions 앱 ID·필수 검사 이름·기대 결과·PR 병합 보호는 유지한다.

사용자는 Windows PC 대신 DGX만 사용하도록 범위를 변경했다. 이 기간에는 Linux PowerShell 7에서 동일 기능 검사를 실행하며 **Windows PowerShell 5.1 호환성은 미검증**으로 표시한다. 한도 복구 후 Windows 검사를 다시 실행해야 한다. 이를 Windows 검증 성공으로 기록하지 않는다.

현재 임시 호스트는 `data@100.120.80.79`, 실행기 이름은 `dev-agent-dgx-temporary`다. 설치 위치는 `/home/data/.local/share/dev-agent-ci/`이고 운영 clone과 분리한다. 실행기 2.338.2, PowerShell 7.7.0, GitHub CLI 2.106.0의 공식 배포 해시를 확인했다. 등록 토큰·`.credentials*`·App 비밀키는 문서·Git·채팅에 복사하지 않는다. 실행기 업데이트는 고정했으며 30일을 넘기면 공식 실행기 업데이트가 필요하다.

실행기와 자원:

- `dev-agent-ci-runner.scope`: 실행 계정 data의 기존 그룹을 유지하며 CPU 200%·메모리 6GiB·태스크 512개로 제한한다. SSH 종료 후 유지를 위해 해당 사용자의 linger를 켰다. 원래 값은 `no`였다. 이 scope는 서버 재부팅 뒤 자동 시작되지 않으므로 다시 시작 후 온라인 상태를 확인한다.
- 전용 BuildKit `dev-agent-ci-dgx`: CPU 2개분·메모리/스왑 합계 3GiB, default-load 사용. 호스트의 기본 빌더는 변경하지 않는다. Docker 실행은 scope 밖이므로 각 Docker 자원을 따로 제한한다.
- 테스트 Compose 서비스: `CI_SERVICE_CPUS=1.0`, `CI_SERVICE_MEMORY=1g`로 각각 제한한다. 기본값은 Docker의 기존 무제한 설정으로 운영 환경에는 자동 적용하지 않는다. 생성 앱·Chromium·CPU 모형 모델의 기존 개별 제한도 유지한다.
- 모델 전환·추론을 요청하거나 운영 8080·DB·기존 모델 컨테이너를 변경하지 않는다. 테스트 전용 프로젝트와 기본 테스트 포트를 사용하며, 다른 테스트 작업과 동시에 실행하지 않는다.

상태 확인은 `gh api repos/KWH9788/dev-agent-local-llm/actions/runners`와 DGX의 `systemctl --user status dev-agent-ci-runner.scope`로 한다. 자격정보 파일은 읽어 출력하지 않는다. 로그는 설치 경로의 `runner-listener.log`와 GitHub job 로그에 남긴다.

재부팅 등으로 scope가 없고 실행 중인 CI 작업도 없을 때만 다음처럼 시작한다. 이미 살아 있는 실행기를 중복 시작하지 않는다.

```bash
cd /home/data/.local/share/dev-agent-ci/runner-linux
export PATH=/home/data/.local/share/dev-agent-ci/powershell:/home/data/.local/share/dev-agent-ci/gh/bin:$PATH
nohup systemd-run --user --scope --unit=dev-agent-ci-runner \
  -p CPUQuota=200% -p MemoryMax=6G -p TasksMax=512 \
  ./run.sh > ../runner-listener.log 2>&1 < /dev/null &
```

### CI 시간 측정과 검증 범위

목표는 이미지·의존성 캐시가 있는 일반 PR의 push→자동 병합 10분 이내다. 최초 다운로드/콜드 빌드는 별도로 기록한다. 현재 비교 가능한 서버 시각은 Actions 실행의 `created_at`부터 PR `mergedAt`까지이며, 정확한 push 시각과 같은 값으로 표시하지 않는다. job의 `started_at`~`completed_at` 합계는 실제 검사 시간이고, 배정 대기·작업 사이 공백·병합 지연은 전체 시간에 포함한다. 단계 로그는 실행기 시계 안에서 구간만 비교한다.

2026-11-26 동일 DGX의 캐시 실행 생성→병합 실측:

| 변경 | 전체 시간 |
| --- | --- |
| [기준 PR #50](https://github.com/KWH9788/dev-agent-local-llm/pull/50) | 21분 3초 |
| [중복 준비 제거 #51](https://github.com/KWH9788/dev-agent-local-llm/pull/51) | 12분 47초 |
| [명령 초기화 공유 #52](https://github.com/KWH9788/dev-agent-local-llm/pull/52) | 10분 25초 |
| [완료 조건 대기 #53](https://github.com/KWH9788/dev-agent-local-llm/pull/53) | 10분 57초 |

#53의 실제 job 합계는 9분 32초였지만 마지막 판정의 배정 대기 67초가 포함돼 전체 목표에는 미달했다. 대기를 제외해 10분 달성으로 처리하지 않는다. 외부 배정 지연 때문에 모든 PR의 10분 상한을 보장하지 못하며, 동일한 전체 검사로 한 번 더 측정한다.

기능 검사는 생략하지 않았다. #53에서 상태/백엔드/대기 경계 172개·브라우저 정상/결함/불완전 관측 17개와 실행·수정·미리보기·납품·재시작·CPU 모형 모델 전환이 통과했다. 실제 모델 추론 품질·Windows PowerShell 5.1·8080 배포의 검증 범위와 구분한다. 세부 근거는 [준비 비용](../implementation/records/2026-11/2026-11-26-ci-runtime-reduction.md), [명령 재사용](../implementation/records/2026-11/2026-11-26-worker-command-reuse.md), [완료 조건 대기](../implementation/records/2026-11/2026-11-26-responsive-waits.md)에 있다.

복구 절차:

1. 계정 사용 한도/결제 문제가 해결된 사실을 확인하고 `gh variable delete CI_RUNNER_MODE --repo KWH9788/dev-agent-local-llm`으로 hosted 경로를 복원한다. 정해진 날짜만으로 자동 복구됐다고 판단하지 않는다.
2. 현재 PR의 정확한 HEAD에서 CI를 다시 실행하고 Windows PowerShell 5.1을 포함한 6개 필수 검사의 실제 성공을 확인한다. 이전 Linux 결과를 Windows 증거로 재사용하지 않는다.
3. 실행 중인 자체 실행기 job이 없는지 확인한 뒤 scope를 중지하고, 위 이름과 일치하는 저장소 실행기만 API로 등록 해제한다. 전용 빌더는 `docker buildx rm dev-agent-ci-dgx`로 정리한다. 다른 빌더·프로젝트·볼륨을 일괄 삭제하지 않는다.
4. 로그와 실행 버전을 보존한 뒤 임시 설치 경로를 정리한다. 다른 사용자 서비스가 linger에 새로 의존하지 않는지 확인하고 기존 `no` 설정으로 복원한다.

실행 장비를 바꾸어도 계정 제한 때문에 작업이 시작되지 않을 수 있다. 실제 작업 수신·필수 검사 성공 전에는 이 대체 경로가 동작한다고 주장하거나 PR을 강제 병합하지 않는다.
