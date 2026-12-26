# Run in Windows PowerShell 5.1 or PowerShell 7. Uses isolated local Git repos; no GitHub writes.
$ErrorActionPreference = 'Stop'
# Preserve the invoking PowerShell edition on Windows, macOS and Linux.
$powerShellExecutable = [System.Diagnostics.Process]::GetCurrentProcess().MainModule.FileName
$source = Split-Path -Parent $PSScriptRoot
$workflow = Join-Path $PSScriptRoot 'team-workflow.ps1'
$fixture = Join-Path ([IO.Path]::GetTempPath()) ('team-workflow-test-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $fixture | Out-Null
function G {
    & git @args | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "Fixture git failed: $args" }
}
function Reject([string]$Label, [scriptblock]$Operation, [string]$Expected) {
    $caught = $false
    try { & $Operation | Out-Host } catch {
        if ($_.Exception.Message -notlike "*$Expected*") { throw }
        $caught = $true
    }
    if (-not $caught) { throw "Expected rejection: $Label" }
    Write-Output "PASS: $Label"
}
$global:mockPr = $null
$global:mockPublished = $false
$global:mockEdited = $false
$global:mockMerged = $false
$global:mockApiFailure = $false
$global:mockAdminRead = $false
$global:mockCheckOverride = $null
$policy = Get-Content (Join-Path $source '.github/main-protection.json') -Raw | ConvertFrom-Json
$global:mockProtection = @{
    enforce_admins=@{enabled=$true}; required_status_checks=@{strict=$true; checks=$policy.required_status_checks.checks}
    required_pull_request_reviews=@{required_approving_review_count=0}
    allow_force_pushes=@{enabled=$false}; allow_deletions=@{enabled=$false}
}
function global:gh {
    $global:LASTEXITCODE = 0
    if ($args[0] -eq 'repo') { '{"nameWithOwner":"fixture/repo"}'; return }
    if ($args[0] -eq 'pr' -and $args[1] -eq 'view') { $global:mockPr | ConvertTo-Json -Depth 5; return }
    if ($args[0] -eq 'api') {
        if ($global:mockApiFailure) { $global:LASTEXITCODE = 1; return }
        if ($args[1] -like '*/check-runs?*') {
            $check = @{id=1; name='main-protection'; head_sha=(git rev-parse HEAD); app=@{id=15368}; status='completed'; conclusion='success'}
            if ($null -ne $global:mockCheckOverride) { $check = $global:mockCheckOverride }
            ConvertTo-Json -InputObject @(@{check_runs=@($check)}) -Depth 10
            return
        }
        if ($args[1] -like '*/branches/main/protection') {
            if (-not $global:mockAdminRead) { throw 'Write collaborator cannot read REST protection.' }
            $global:mockProtection | ConvertTo-Json -Depth 10
            return
        }
        throw "Unexpected API endpoint: $args"
    }
    if ($args[0] -eq 'pr' -and $args[1] -eq 'list') {
        if ($global:mockPublished) { '[{"number":1,"url":"https://example.invalid/pr/1"}]' } else { '[]' }
        return
    }
    if ($args[0] -eq 'pr' -and $args[1] -eq 'create') { $global:mockPublished = $true; 'https://example.invalid/pr/1'; return }
    if ($args[0] -eq 'pr' -and $args[1] -eq 'edit') { $global:mockEdited = $true; return }
    if ($args[0] -eq 'pr' -and $args[1] -eq 'merge') { $global:mockMerged = $true; return }
    throw "Unexpected GitHub operation in test: $args"
}
Push-Location $fixture
try {
    G clone --bare $source remote.git
    G --git-dir remote.git update-ref refs/heads/main HEAD
    G --git-dir remote.git symbolic-ref HEAD refs/heads/main
    G clone (Join-Path $fixture 'remote.git') work
    Set-Location work
    G config user.name Fixture
    G config user.email fixture@example.invalid
    G switch main
    & $workflow -Action Start -Name safety-test | Out-Host
    if ((git branch --show-current) -ne 'codex/safety-test') { throw 'Start did not switch branch.' }
    if ((git rev-parse HEAD) -ne (git rev-parse origin/main)) { throw 'Start did not use origin/main.' }
    Write-Output 'PASS: Start uses latest main and creates task branch'
    Reject 'existing branch preserved' { & $workflow -Action Start -Name safety-test } 'already exists'
    [IO.File]::WriteAllText((Join-Path (Get-Location) 'untracked.txt'), 'preserve me')
    Reject 'dirty start rejected' { & $workflow -Action Start -Name other } 'must be clean'
    Reject 'untracked publish rejected' { & $workflow -Action Publish -Title Test -BodyFile README.md } 'Untracked files'
    G add untracked.txt
    & $workflow -Action Publish -Title 'Fixture task' -BodyFile README.md | Out-Host
    if (-not $global:mockPublished) { throw 'Empty PR list did not create a PR.' }
    & $workflow -Action Publish -Title 'Fixture task' -BodyFile README.md | Out-Host
    if (-not $global:mockEdited) { throw 'Existing PR was not updated.' }
    Write-Output 'PASS: Publish creates a PR for an empty list and updates an existing PR'
    if (-not $global:mockMerged) { throw 'Write collaborator did not request auto-merge.' }
    $global:mockMerged = $false
    $global:mockApiFailure = $true
    Reject 'query failure blocks Publish merge' { & $workflow -Action Publish -Title 'Fixture task' -BodyFile README.md } 'Cannot read protection check evidence'
    if ($global:mockMerged) { throw 'Failed protection query still requested merge.' }
    $global:mockApiFailure = $false
    $waitProtection = Join-Path $source 'scripts/wait-protection-check.ps1'
    $evidenceSha = git rev-parse HEAD
    $goodCheck = @{id=1; name='main-protection'; head_sha=$evidenceSha; app=@{id=15368}; status='completed'; conclusion='success'}
    foreach ($conclusion in @('failure', 'cancelled', 'skipped', 'neutral', 'timed_out', 'action_required', 'stale', $null)) {
        $global:mockCheckOverride = $goodCheck.Clone()
        $global:mockCheckOverride.conclusion = $conclusion
        Reject "unsuccessful evidence $conclusion rejected" { & $waitProtection -Repository fixture/repo -HeadSha $evidenceSha -TimeoutSeconds 0 } 'did not succeed'
    }
    foreach ($field in @('head_sha', 'name', 'app', 'status')) {
        $global:mockCheckOverride = $goodCheck.Clone()
        $global:mockCheckOverride[$field] = $null
        Reject "missing evidence $field rejected" { & $waitProtection -Repository fixture/repo -HeadSha $evidenceSha -TimeoutSeconds 0 } 'Timed out'
    }
    $global:mockCheckOverride = $goodCheck.Clone()
    $global:mockCheckOverride.app = @{id=1}
    Reject 'foreign evidence app rejected' { & $waitProtection -Repository fixture/repo -HeadSha $evidenceSha -TimeoutSeconds 0 } 'Timed out'
    $global:mockCheckOverride = $goodCheck.Clone()
    $global:mockCheckOverride.head_sha = '0000000000000000000000000000000000000000'
    Reject 'previous commit evidence rejected' { & $waitProtection -Repository fixture/repo -HeadSha $evidenceSha -TimeoutSeconds 0 } 'Timed out'
    $global:mockCheckOverride = @()
    Reject 'absent evidence rejected' { & $waitProtection -Repository fixture/repo -HeadSha $evidenceSha -TimeoutSeconds 0 } 'Timed out'
    $newFailure = $goodCheck.Clone()
    $newFailure.id = 2
    $newFailure.conclusion = 'failure'
    $global:mockCheckOverride = @($goodCheck, $newFailure)
    Reject 'old success cannot hide newer failure' { & $waitProtection -Repository fixture/repo -HeadSha $evidenceSha -TimeoutSeconds 0 } 'did not succeed'
    $global:mockCheckOverride = $null
    $global:mockAdminRead = $true
    $checkProtection = Join-Path $source 'scripts/check-main-protection.ps1'
    $goodRule = $global:mockProtection
    $global:mockProtection = $null
    Reject 'missing rule rejected' { & $checkProtection -Repository fixture/repo } 'main protection is incomplete'
    $global:mockProtection = $goodRule
    foreach ($flag in @('enforce_admins', 'allow_force_pushes', 'allow_deletions')) {
        $original = $global:mockProtection[$flag].enabled
        $global:mockProtection[$flag].enabled = -not $original
        Reject "weakened $flag rejected" { & $checkProtection -Repository fixture/repo } 'main protection is incomplete'
        $global:mockProtection[$flag].enabled = $null
        Reject "missing $flag rejected" { & $checkProtection -Repository fixture/repo } 'main protection is incomplete'
        $global:mockProtection[$flag].enabled = $original
    }
    $global:mockProtection.required_status_checks.strict = $false
    Reject 'non-strict checks rejected' { & $checkProtection -Repository fixture/repo } 'main protection is incomplete'
    $global:mockProtection.required_status_checks.strict = $true
    $reviews = $global:mockProtection.required_pull_request_reviews
    $global:mockProtection.required_pull_request_reviews = $null
    Reject 'missing PR requirement rejected' { & $checkProtection -Repository fixture/repo } 'main protection is incomplete'
    $global:mockProtection.required_pull_request_reviews = $reviews
    $checks = $global:mockProtection.required_status_checks.checks
    foreach ($check in $checks) {
        $global:mockProtection.required_status_checks.checks = @($checks | Where-Object { $_.context -ne $check.context })
        Reject "missing $($check.context) rejected" { & $checkProtection -Repository fixture/repo } 'Missing GitHub Actions required check'
    }
    $global:mockProtection.required_status_checks.checks = $checks
    $checks[0].app_id = 1
    Reject 'wrong check provider rejected' { & $checkProtection -Repository fixture/repo } 'Missing GitHub Actions required check'
    $checks[0].app_id = $null
    Reject 'unbound check provider rejected' { & $checkProtection -Repository fixture/repo } 'Missing GitHub Actions required check'
    $checks[0].app_id = 15368
    & $checkProtection -Repository fixture/repo
    $headSha = git rev-parse HEAD
    $global:mockPr = @{ state='OPEN'; baseRefName='main'; headRefName='codex/safety-test'; headRefOid=$headSha; isCrossRepository=$false; mergeCommit=@{oid=$headSha} }
    Reject 'unmerged cleanup rejected' { & $workflow -Action Complete -PullRequest 1 } 'Cleanup requires'
    $global:mockPr.state = 'MERGED'
    $global:mockPr.headRefOid = '0000000000000000000000000000000000000000'
    Reject 'additional local commits preserved' { & $workflow -Action Complete -PullRequest 1 } 'Cleanup requires'
    $global:mockPr.headRefOid = $headSha
    G push origin HEAD:refs/heads/codex/safety-test
    G switch main
    G merge --squash codex/safety-test
    G commit -m 'Fixture squash'
    $mergeSha = git rev-parse HEAD
    G push origin main
    G switch codex/safety-test
    $global:mockPr.mergeCommit.oid = $mergeSha
    & $workflow -Action Complete -PullRequest 1 | Out-Host
    if ((git branch --show-current) -ne 'main') { throw 'Cleanup did not switch to main.' }
    if (git branch --list codex/safety-test) { throw 'Local branch was not deleted.' }
    if (git ls-remote --heads origin refs/heads/codex/safety-test) { throw 'Remote branch was not deleted.' }
    Write-Output 'PASS: squash merge cleanup removes only verified local/remote task branch'
    Reject 'publish from main rejected' { & $workflow -Action Publish -Title Test -BodyFile README.md } 'current codex/'
    # Verify isolated worktree creation and linked-worktree Complete while primary checkout holds main.
    $wtInside = Join-Path (Get-Location) 'nested-worktrees'
    Reject 'nested worktree root rejected' { & $workflow -Action Start -Name wt-bad -WorktreeRoot $wtInside } 'must be outside'
    $wtRoot = Join-Path $fixture 'wt-root'
    & $workflow -Action Start -Name wt-task -WorktreeRoot $wtRoot | Out-Host
    $wtPath = Join-Path $wtRoot 'wt-task'
    if (-not (Test-Path -LiteralPath $wtPath -PathType Container)) { throw 'Worktree Start did not create directory.' }
    Push-Location $wtPath
    try {
        if ((git branch --show-current) -ne 'codex/wt-task') { throw 'Worktree Start did not create branch.' }
        [IO.File]::WriteAllText((Join-Path $wtPath 'wt-only.txt'), 'isolated')
        G add wt-only.txt
        G commit -m 'Worktree task'
        $wtSha = git rev-parse HEAD
        G push origin HEAD:refs/heads/codex/wt-task
        $primary = Join-Path $fixture 'work'
        G -C $primary merge --squash codex/wt-task
        G -C $primary commit -m 'Fixture worktree squash'
        $wtMergeSha = (git -C $primary rev-parse HEAD)
        G -C $primary push origin main
        $global:mockPr = @{ state='MERGED'; baseRefName='main'; headRefName='codex/wt-task'; headRefOid=$wtSha; isCrossRepository=$false; mergeCommit=@{oid=$wtMergeSha} }
        & $workflow -Action Complete -PullRequest 2 | Out-Host
        if (-not [string]::IsNullOrEmpty((git branch --show-current))) { throw 'Linked worktree did not detach at origin/main.' }
        if ((git rev-parse HEAD) -ne (git rev-parse origin/main)) { throw 'Linked worktree did not advance to origin/main.' }
        if (git branch --list codex/wt-task) { throw 'Linked worktree local branch was not deleted.' }
        if (git ls-remote --heads origin refs/heads/codex/wt-task) { throw 'Linked worktree remote branch was not deleted.' }
        if ((git -C $primary branch --show-current) -ne 'main') { throw 'Primary main checkout was altered.' }
        Write-Output 'PASS: linked worktree Complete detaches cleanly without conflicting with primary main'
    } finally {
        Pop-Location
        G worktree remove --force $wtPath
    }
    $initWorkspace = Join-Path $source 'scripts/init-worktree-workspace.ps1'
    Reject 'workspace root inside repo rejected' { & $initWorkspace -WorkspaceRoot $wtInside } 'must be outside'
    Reject 'workspace root wrapping repo rejected' { & $initWorkspace -WorkspaceRoot $fixture } 'must not wrap'
    $wsRoot = Join-Path ([IO.Path]::GetTempPath()) ('dev-agent-ws-test-' + [guid]::NewGuid().ToString('N'))
    try {
        & $initWorkspace -WorkspaceRoot $wsRoot -Roles @('requirements', 'qa') | Out-Host
        foreach ($expectedDir in @('worktrees/requirements', 'worktrees/qa', 'runtime/env', 'runtime/pr-bodies', 'runtime/workspace/official-docs')) {
            if (-not (Test-Path -LiteralPath (Join-Path $wsRoot $expectedDir) -PathType Container)) {
                throw "Missing expected workspace directory: $expectedDir"
            }
        }
        if (-not (Test-Path -LiteralPath (Join-Path $wsRoot 'README.md') -PathType Leaf)) { throw 'Missing workspace README.md.' }
        # Idempotent re-run must preserve existing worktrees.
        & $initWorkspace -WorkspaceRoot $wsRoot -Roles @('requirements', 'qa') | Out-Host
        Write-Output 'PASS: init-worktree-workspace creates isolated role worktrees and runtime layout idempotently'
    } finally {
        foreach ($r in @('requirements', 'qa')) {
            $p = Join-Path $wsRoot "worktrees/$r"
            if (Test-Path -LiteralPath $p) { & git worktree remove --force $p | Out-Null }
        }
        if (Test-Path -LiteralPath $wsRoot) { Remove-Item -Recurse -Force $wsRoot }
    }
    # Exercise real check failures in this disposable repository.
    [IO.File]::WriteAllText((Join-Path (Get-Location) 'AGENTS.md'), 'missing decision IDs')
    & $powerShellExecutable -NoProfile -ExecutionPolicy Bypass -File (Join-Path $source 'scripts/check-decisions.ps1') -RepositoryRoot (Get-Location) | Out-Host
    if ($LASTEXITCODE -eq 0) { throw 'Missing decision IDs were accepted.' }
    Write-Output 'PASS: missing decision IDs fail validation'
    [IO.File]::WriteAllText((Join-Path (Get-Location) 'whitespace.txt'), "bad trailing space `n")
    G add whitespace.txt
    & git diff --cached --check | Out-Host
    if ($LASTEXITCODE -eq 0) { throw 'Trailing whitespace was accepted.' }
    Write-Output 'PASS: trailing whitespace fails validation'
    Write-Output "PASS: all workflow tests. Fixture evidence: $fixture"
} finally {
    Pop-Location
    Remove-Item Function:\gh
    Remove-Variable mockPr,mockPublished,mockEdited,mockProtection,mockMerged,mockApiFailure,mockAdminRead,mockCheckOverride -Scope Global
}

# Negative tests intentionally leave a nonzero native exit code. Reach here only when every assertion passed.
exit 0
