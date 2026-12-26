[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Start', 'Publish', 'Complete')][string]$Action,
    [string]$Name,
    [string]$WorktreeRoot,
    [string]$Title,
    [string]$BodyFile,
    [int]$PullRequest
)
$ErrorActionPreference = 'Stop'
# Preserve the invoking PowerShell edition on Windows, macOS and Linux.
$powerShellExecutable = [System.Diagnostics.Process]::GetCurrentProcess().MainModule.FileName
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
function Resolve-FullPath([string]$Base, [string]$PathValue) {
    if ([IO.Path]::IsPathRooted($PathValue)) {
        return [IO.Path]::GetFullPath($PathValue).TrimEnd('\', '/')
    }
    return [IO.Path]::GetFullPath((Join-Path $Base $PathValue)).TrimEnd('\', '/')
}
function Test-IsSameOrSubPath([string]$Candidate, [string]$Base) {
    $comparison = if ($env:OS -eq 'Windows_NT') { [StringComparison]::OrdinalIgnoreCase } else { [StringComparison]::Ordinal }
    if ([string]::Equals($Candidate, $Base, $comparison)) { return $true }
    $prefix = $Base + [IO.Path]::DirectorySeparatorChar
    return $Candidate.StartsWith($prefix, $comparison)
}
$root = Invoke-Git @('rev-parse', '--show-toplevel')
$rootFull = [IO.Path]::GetFullPath($root).TrimEnd('\', '/')
Push-Location $root
try {
    $branch = Invoke-Git @('branch', '--show-current')
    if ($Action -eq 'Start') {
        if ($Name -notmatch '^[a-z0-9][a-z0-9-]{0,60}$') { throw 'Name must be a short lowercase task slug.' }
        if (-not $WorktreeRoot) { Clean }
        Invoke-Git @('fetch', 'origin', 'main')
        $newBranch = "codex/$Name"
        if (Invoke-Git @('branch', '--list', $newBranch)) { throw "Local branch already exists: $newBranch" }
        if (Invoke-Git @('ls-remote', '--heads', 'origin', "refs/heads/$newBranch")) { throw "Remote branch already exists: $newBranch" }
        if ($WorktreeRoot) {
            $resolvedRoot = Resolve-FullPath (Get-Location).Path $WorktreeRoot
            if (Test-IsSameOrSubPath $resolvedRoot $rootFull) {
                throw 'WorktreeRoot must be outside the Git repository to prevent nested path conflicts.'
            }
            $target = Join-Path $resolvedRoot $Name
            if (Test-Path -LiteralPath $target) { throw "Worktree path already exists: $target" }
            if (-not (Test-Path -LiteralPath $resolvedRoot)) { New-Item -ItemType Directory -Path $resolvedRoot -Force | Out-Null }
            Invoke-Git @('worktree', 'add', '--no-track', '-b', $newBranch, $target, 'origin/main')
            Write-Output "Created worktree '$target' on branch '$newBranch'."
            return
        }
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
        Run $powerShellExecutable @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', 'scripts/check-decisions.ps1')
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
        $sha = Invoke-Git @('rev-parse', 'HEAD')
        # The App verifies protections in CI; collaborators only read its evidence.
        & (Join-Path $PSScriptRoot 'wait-protection-check.ps1') -Repository $repo -HeadSha $sha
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
    $gitDir = Resolve-FullPath $rootFull (Invoke-Git @('rev-parse', '--git-dir'))
    $commonDir = Resolve-FullPath $rootFull (Invoke-Git @('rev-parse', '--git-common-dir'))
    $comparison = if ($env:OS -eq 'Windows_NT') { [StringComparison]::OrdinalIgnoreCase } else { [StringComparison]::Ordinal }
    $isLinkedWorktree = -not [string]::Equals($gitDir, $commonDir, $comparison)
    if ($isLinkedWorktree) {
        Invoke-Git @('switch', '--detach', 'origin/main')
        Invoke-Git @('branch', '-D', $branch)
        Write-Output "Cleaned merged PR #$PullRequest in linked worktree; detached at origin/main."
        return
    }
    Invoke-Git @('switch', 'main')
    Invoke-Git @('merge', '--ff-only', 'origin/main')
    # Squash merges are not ancestors: exact merged PR HEAD was verified above.
    Invoke-Git @('branch', '-D', $branch)
    Write-Output "Cleaned merged PR #$PullRequest; main is current."
} finally {
    Pop-Location
}
