# 팀 개발 / GitHub / Spark 실행

- 저장소: https://github.com/KWH9788/dev-agent-local-llm (비공개)
- 기본 브랜치: `main`
- 데스크톱: `C:\Users\김우현\Documents\ChatGPT\dev-agent-local-llm`
- Spark: `data@100.120.80.79:/home/data/dev-agent-local-llm`
- 결정: [TEAM-001~005](../planning/team-github-decisions.md)

## 두 사람의 작업 원칙

각자 별도 clone에서 주로 Codex를 사용한다. 한 작업은 한 `codex/<작업명>` 브랜치와 한 PR로 관리한다. 동시에 같은 폴더를 편집하지 않는다. 같은 PC에서 병렬 작업할 때는 별도 worktree를 사용한다. 이름 충돌 시 작업자 식별자나 짧은 접미사를 붙인다.

작업 지시는 커밋·푸시·PR 생성과 검사 통과 후 자동 병합까지 포함한다. 사용자가 로컬 작업만 요청하면 그 범위를 따른다. 핵심 결정 변경 확인과 제품 납품 승인은 계속 별도로 필요하다.

## 작업 시작

Windows PowerShell 5.1 또는 PowerShell 7, Git, 인증된 GitHub CLI가 필요하다. `gh auth login`은 각자 본인 계정으로 완료한다. 토큰은 저장소에 넣지 않는다.

```powershell
git status --short
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/team-workflow.ps1 -Action Start -Name feature-name
```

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

본문은 실제 문제·결과·관련 결정·검증·한계를 담은 UTF-8 파일로 먼저 작성한다. Publish는 미선택 파일이 남으면 중단한다. 명시적으로 stage한 변경을 검사하고 커밋하며, 기존 커밋만 있는 재실행도 지원한다. branch push 후 PR을 만들거나 갱신하고 보호 규칙을 조회한 뒤 squash 자동 병합을 요청한다. `--admin`으로 우회하지 않는다.

협업자는 본인의 Write 계정을 유지한다. `check-main-protection.ps1`은 GraphQL의 `ref(qualifiedName: "refs/heads/main").branchProtectionRule`로 main에 실제 적용된 보호 규칙을 조회한다. REST 보호 조회의 관리자 읽기 권한을 요구하지 않도록 조회 경로를 바꾼 것이며, 404나 조회 오류를 무시하는 방식이 아니다. 관리자 보호, 최신 main 필수, PR 필수, 강제 푸시·삭제 금지와 GitHub Actions 앱에 연결된 필수 검사 5개를 확인한다. 오류·누락·약화된 설정이면 자동 병합 요청을 중단한다.

PR CI의 `decision-structure`에서도 `contents: read`만 가진 기본 `GITHUB_TOKEN`으로 같은 실서버 조회를 실행한다. 관리자 PAT 공유나 협업자의 관리자 승격은 필요하지 않다. 개인 토큰의 저장소 접근 제한, 인증 만료 또는 네트워크 오류는 별도 해결해야 하며, 조회 실패 시 보호 검증을 건너뛰지 않는다.

이미 PR을 만든 뒤 기존 REST 조회에서 멈춘 협업자는 미커밋 작업을 보존하고 자기 작업 브랜치에 최신 `origin/main`을 merge한 다음, 검사와 Publish를 다시 실행한다. PR 본문 파일도 준비한다. 다른 사람의 clone이나 브랜치는 대신 정리하지 않는다.

```powershell
git status --short
git fetch origin main
git merge origin/main
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/check-main-protection.ps1 -Repository KWH9788/dev-agent-local-llm
```

참고: [GraphQL 브랜치 보호 필드](https://docs.github.com/en/graphql/reference/branches), [Write 사용자의 자동 병합](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/automatically-merging-a-pull-request).

GitHub 설정:
- PR을 통해서만 main에 반영, 관리자에도 보호 적용. 리뷰 승인 인원은 0명.
- 최신 main 반영 필수. 강제 푸시 및 main 삭제 금지.
- GitHub Actions의 `decision-structure`, `whitespace`, `foundation-runtime`, `interview-runtime`, `required-checks` 필수.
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

Complete는 작업 트리가 깨끗하고 PR이 같은 저장소·main 대상이며 현재 작업 브랜치와 HEAD가 병합된 PR에 정확히 일치하는지 검사한다. 병합 커밋이 origin/main에 있는지 확인하고 원격 브랜치가 남았으면 동일 SHA에 대한 lease 조건으로 삭제한다. main을 fast-forward 갱신한 뒤 로컬 작업 브랜치를 삭제한다. squash는 원래 작업 커밋이 main의 조상이 아니므로 이 증거 확인 후에만 로컬 `branch -D`를 사용한다. 추가 커밋, 미병합 PR, 변경 파일은 보존한다. 다른 worktree가 main을 사용 중이면 자동 정리를 중단하고 해당 checkout에서 main 갱신 후 정리한다.

main이 앞선 경우 작업 브랜치에서 `git fetch origin main`, `git merge origin/main` 후 검사·Publish를 반복한다. 충돌은 기존 요구사항에 맞게 해결하고 불명확하면 보고한다. CORE-007의 자동 수정 횟수 제한은 제품 내부 에이전트에 적용하며 이 Git 운영 절차에는 적용하지 않는다.

## 보호 설정 관리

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
