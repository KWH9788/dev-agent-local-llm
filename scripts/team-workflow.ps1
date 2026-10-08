[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Start', 'Publish', 'Complete')][string]$Action,
    [string]$Name,
    [string]$Title,
    [string]$BodyFile,
    [int]$PullRequest
)
$ErrorActionPreference = 'Stop'
function Run([string]$Command, [string[]]$Arguments) {
    $output = & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Command failed (exit $LASTEXITCODE): $($Arguments -join ' ')" }
    return $output
}
function Invoke-Git([string[]]$Arguments) { Run 'git' $Arguments }
function Invoke-Gh([string[]]$Arguments) { Run 'gh' $Arguments }
function Clean {
    if (Invoke-Git @('status', '--porcelain')) { throw 'Working tree must be clean; preserve and resolve existing changes first.' }
}
$root = Invoke-Git @('rev-parse', '--show-toplevel')
Push-Location $root
try {
    $branch = Invoke-Git @('branch', '--show-current')
    if ($Action -eq 'Start') {
        Clean
        if ($Name -notmatch '^[a-z0-9][a-z0-9-]{0,60}$') { throw 'Name must be a short lowercase task slug.' }
        Invoke-Git @('fetch', 'origin', 'main')
        $newBranch = "codex/$Name"
        if (Invoke-Git @('branch', '--list', $newBranch)) { throw "Local branch already exists: $newBranch" }
        if (Invoke-Git @('ls-remote', '--heads', 'origin', "refs/heads/$newBranch")) { throw "Remote branch already exists: $newBranch" }
        Invoke-Git @('switch', '--no-track', '-c', $newBranch, 'origin/main')
        return
    }
    if ($branch -notlike 'codex/*') { throw 'Publish/Complete require the current codex/ task branch.' }
    $repo = (Invoke-Gh @('repo', 'view', '--json', 'nameWithOwner') | ConvertFrom-Json).nameWithOwner
    if ($Action -eq 'Publish') {
        if (-not $Title -or -not $BodyFile -or -not (Test-Path -LiteralPath $BodyFile -PathType Leaf)) {
            throw 'Publish requires Title and an existing BodyFile.'
        }
        # Only explicitly staged files are committed. Never sweep unrelated changes into a PR.
        if (Invoke-Git @('diff', '--name-only')) { throw 'Unstaged tracked changes remain; review and stage task files first.' }
        if (Invoke-Git @('ls-files', '--others', '--exclude-standard')) { throw 'Untracked files remain; review them before publishing.' }
        Invoke-Git @('fetch', 'origin', 'main')
        $base = Invoke-Git @('merge-base', 'origin/main', 'HEAD')
        Invoke-Git @('diff', '--cached', '--check', $base)
        Run 'powershell' @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', 'scripts/check-decisions.ps1')
        if (Invoke-Git @('diff', '--cached', '--name-only')) { Invoke-Git @('commit', '-m', $Title) }
        Clean
        if ((Invoke-Git @('rev-list', '--count', 'origin/main..HEAD')) -eq '0') { throw 'No task commits to publish.' }
        Invoke-Git @('push', '--set-upstream', 'origin', $branch)
        $prs = @(Invoke-Gh @('pr', 'list', '--repo', $repo, '--head', $branch, '--base', 'main', '--state', 'open', '--json', 'number,url') | ConvertFrom-Json | ForEach-Object { $_ })
        if ($prs.Count -gt 1) { throw 'Multiple matching PRs; inspect before proceeding.' }
        if ($prs.Count -eq 0) {
            Invoke-Gh @('pr', 'create', '--repo', $repo, '--base', 'main', '--head', $branch, '--title', $Title, '--body-file', $BodyFile)
        } else {
            Invoke-Gh @('pr', 'edit', [string]$prs[0].number, '--repo', $repo, '--title', $Title, '--body-file', $BodyFile)
        }
        # Refuse automatic merging if server-side protections are missing or weakened.
        $protection = Invoke-Gh @('api', "repos/$repo/branches/main/protection") | ConvertFrom-Json
        $required = @('decision-structure', 'whitespace', 'required-checks')
        if (-not $protection.enforce_admins.enabled -or -not $protection.required_status_checks.strict -or
            $null -eq $protection.required_pull_request_reviews) { throw 'main protection is incomplete.' }
        foreach ($check in $required) {
            if (-not @($protection.required_status_checks.checks | Where-Object { $_.context -eq $check -and $_.app_id -eq 15368 }).Count) {
                throw "Missing GitHub Actions required check: $check"
            }
        }
        $sha = Invoke-Git @('rev-parse', 'HEAD')
        Invoke-Gh @('pr', 'merge', $branch, '--repo', $repo, '--auto', '--squash', '--match-head-commit', $sha)
        Write-Output 'Auto-merge requested. Monitor the PR; run Complete only after MERGED.'
        return
    }
    Clean
    if ($PullRequest -le 0) { throw 'Complete requires the merged PullRequest number.' }
    $pr = Invoke-Gh @('pr', 'view', [string]$PullRequest, '--repo', $repo, '--json', 'state,baseRefName,headRefName,headRefOid,mergeCommit,isCrossRepository') | ConvertFrom-Json
    $sha = Invoke-Git @('rev-parse', 'HEAD')
    if ($pr.state -ne 'MERGED' -or $pr.baseRefName -ne 'main' -or $pr.headRefName -ne $branch -or
        $pr.isCrossRepository -or $pr.headRefOid -ne $sha -or -not $pr.mergeCommit.oid) {
        throw 'Cleanup requires a merged same-repository PR matching this branch and exact local HEAD.'
    }
    Invoke-Git @('fetch', '--prune', 'origin')
    Invoke-Git @('merge-base', '--is-ancestor', $pr.mergeCommit.oid, 'origin/main')
    # Never delete a remotely advanced branch. Lease guards a concurrent push during cleanup.
    $remote = Invoke-Git @('ls-remote', '--heads', 'origin', "refs/heads/$branch")
    if ($remote) {
        $remoteSha = ($remote -split '\s+')[0]
        if ($remoteSha -ne $sha) { throw 'Remote task branch has additional commits; preserve it.' }
        Invoke-Git @('push', "--force-with-lease=refs/heads/${branch}:$sha", 'origin', ":refs/heads/$branch")
    }
    Invoke-Git @('switch', 'main')
    Invoke-Git @('merge', '--ff-only', 'origin/main')
    # Squash merges are not ancestors: exact merged PR HEAD was verified above.
    Invoke-Git @('branch', '-D', $branch)
    Write-Output "Cleaned merged PR #$PullRequest; main is current."
} finally {
    Pop-Location
}
