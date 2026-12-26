[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$WorkspaceRoot,
    [string[]]$Roles = @('requirements', 'development', 'qa', 'platform'),
    [string]$RepositoryRoot
)
$ErrorActionPreference = 'Stop'

function Invoke-Git([string[]]$Arguments) {
    $output = & git @Arguments
    if ($LASTEXITCODE -ne 0) { throw "git failed (exit $LASTEXITCODE): $($Arguments -join ' ')" }
    return $output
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

if ($RepositoryRoot) {
    $repo = Resolve-FullPath (Get-Location).Path $RepositoryRoot
} else {
    $repo = [IO.Path]::GetFullPath((Invoke-Git @('rev-parse', '--show-toplevel'))).TrimEnd('\', '/')
}

Push-Location $repo
try {
    $repoFull = [IO.Path]::GetFullPath((Invoke-Git @('rev-parse', '--show-toplevel'))).TrimEnd('\', '/')
    $workspaceFull = Resolve-FullPath (Get-Location).Path $WorkspaceRoot
    if (Test-IsSameOrSubPath $workspaceFull $repoFull) {
        throw 'WorkspaceRoot must be outside the Git repository to avoid nested path and merge conflicts.'
    }
    if (Test-IsSameOrSubPath $repoFull $workspaceFull) {
        throw 'WorkspaceRoot must not wrap the existing Git repository directly; choose a sibling directory.'
    }
    foreach ($role in $Roles) {
        if ($role -notmatch '^[a-z0-9][a-z0-9-]{0,30}$') {
            throw "Invalid role name '$role'. Use lowercase letters, digits, and hyphens."
        }
    }

    Invoke-Git @('fetch', 'origin', 'main')

    $worktreesDir = Join-Path $workspaceFull 'worktrees'
    $runtimeDirs = @(
        'runtime/env',
        'runtime/logs',
        'runtime/pr-bodies',
        'runtime/workspace/artifacts',
        'runtime/workspace/logs',
        'runtime/workspace/official-docs',
        'runtime/workspace/projects'
    )
    New-Item -ItemType Directory -Path $worktreesDir -Force | Out-Null
    foreach ($rel in $runtimeDirs) {
        New-Item -ItemType Directory -Path (Join-Path $workspaceFull $rel) -Force | Out-Null
    }

    $existingWorktrees = [System.Collections.Generic.HashSet[string]]::new(
        $(if ($env:OS -eq 'Windows_NT') { [StringComparer]::OrdinalIgnoreCase } else { [StringComparer]::Ordinal })
    )
    foreach ($line in (Invoke-Git @('worktree', 'list', '--porcelain'))) {
        if ($line -like 'worktree *') {
            $path = $line.Substring('worktree '.Length).Trim()
            [void]$existingWorktrees.Add([IO.Path]::GetFullPath($path).TrimEnd('\', '/'))
        }
    }

    foreach ($role in $Roles) {
        $target = [IO.Path]::GetFullPath((Join-Path $worktreesDir $role)).TrimEnd('\', '/')
        if ($existingWorktrees.Contains($target)) {
            Write-Output "Preserved existing worktree: $target"
            continue
        }
        if ((Test-Path -LiteralPath $target) -and (Get-ChildItem -LiteralPath $target -Force | Select-Object -First 1)) {
            throw "Refusing to overwrite non-empty directory that is not a registered worktree: $target"
        }
        Invoke-Git @('worktree', 'add', '--detach', $target, 'origin/main')
        Write-Output "Created worktree: $target (detached at origin/main)"
    }

    $readmePath = Join-Path $workspaceFull 'README.md'
    $readme = @"
# Dev-Agent Worktree Workspace

This workspace root lives **outside** the Git repository so runtime files, environment settings, and parallel domain worktrees never collide during branch switches or PR merges.

## Layout

- `worktrees/requirements/` - Requirements Engine (`engines/requirements/`, `tests/backend/unit/requirements/`)
- `worktrees/development/` - Development Engine (`engines/development/`, `tests/backend/unit/development/`)
- `worktrees/qa/` - QA Engine (`engines/qa/`, `tests/backend/unit/qa/`, `tests/e2e/`)
- `worktrees/platform/` - Platform & Shared Integration (`platform/`, `config/`, `scripts/`, `main.py`, `main.jsx`, `AGENTS.md`, `docs/`)
- `runtime/env/` - Per-worktree `.env` files (`COMPOSE_PROJECT_NAME`, `HTTP_PORT`, `PREVIEW_PORT`, `DEV_AGENT_WORKSPACE_ROOT`)
- `runtime/pr-bodies/` - Temporary PR description files outside Git
- `runtime/workspace/` - Host worker lockfiles, logs, and read-only official docs snapshots
- `runtime/logs/` - Local session and diagnostic logs

## Merge Conflict Prevention Rules

1. Never edit directly on `main`. Each role worktree starts detached at `origin/main` and creates a `codex/<role>-<task>` branch via `scripts/team-workflow.ps1 -Action Start -Name <role>-<task>`.
2. Keep edits inside your role's owned paths. Route shared entrypoint wiring (`main.py`, `main.jsx`, `config/`, `AGENTS.md`, `docs/architecture/repository-map.md`) through `worktrees/platform/`.
3. After PR merge, run `scripts/team-workflow.ps1 -Action Complete -PullRequest <number>` inside the same worktree; it detaches back to `origin/main` and removes the merged branch without touching the primary `main` checkout.
"@
    [IO.File]::WriteAllText($readmePath, $readme, [Text.UTF8Encoding]::new($false))
    Write-Output "PASS: worktree workspace ready at $workspaceFull"
} finally {
    Pop-Location
}
