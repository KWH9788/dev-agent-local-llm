# Run in Windows PowerShell 5.1 or PowerShell 7. Uses isolated local Git repos; no GitHub writes.
$ErrorActionPreference = 'Stop'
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
$global:mockProtection = Get-Content (Join-Path $source '.github/main-protection.json') -Raw | ConvertFrom-Json
$global:mockProtection.enforce_admins = @{enabled=$true}
function global:gh {
    $global:LASTEXITCODE = 0
    if ($args[0] -eq 'repo') { '{"nameWithOwner":"fixture/repo"}'; return }
    if ($args[0] -eq 'pr' -and $args[1] -eq 'view') { $global:mockPr | ConvertTo-Json -Depth 5; return }
    if ($args[0] -eq 'api') { $global:mockProtection | ConvertTo-Json -Depth 8; return }
    if ($args[0] -eq 'pr' -and $args[1] -eq 'list') {
        if ($global:mockPublished) { '[{"number":1,"url":"https://example.invalid/pr/1"}]' } else { '[]' }
        return
    }
    if ($args[0] -eq 'pr' -and $args[1] -eq 'create') { $global:mockPublished = $true; 'https://example.invalid/pr/1'; return }
    if ($args[0] -eq 'pr' -and $args[1] -eq 'edit') { $global:mockEdited = $true; return }
    if ($args[0] -eq 'pr' -and $args[1] -eq 'merge') { return }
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
    # Exercise real check failures in this disposable repository.
    [IO.File]::WriteAllText((Join-Path (Get-Location) 'AGENTS.md'), 'missing decision IDs')
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $source 'scripts/check-decisions.ps1') -RepositoryRoot (Get-Location) | Out-Host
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
    Remove-Variable mockPr,mockPublished,mockEdited,mockProtection -Scope Global
}

# Negative tests intentionally leave a nonzero native exit code. Reach here only when every assertion passed.
exit 0
