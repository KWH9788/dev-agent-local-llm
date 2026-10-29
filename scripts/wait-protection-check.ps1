[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Repository,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-f]{40}$')][string]$HeadSha,
    [ValidateRange(0, 1800)][int]$TimeoutSeconds = 600
)
$ErrorActionPreference = 'Stop'
if ($Repository -notmatch '^[^/]+/[^/]+$') { throw 'Repository must be owner/name.' }
$deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
Write-Output 'Waiting for main-protection CI on the published commit (no administrator token needed locally).'
do {
    $raw = & gh api "repos/$Repository/commits/$HeadSha/check-runs?per_page=100&filter=latest" --paginate --slurp
    if ($LASTEXITCODE -ne 0) { throw 'Cannot read protection check evidence; merging is blocked.' }
    $pages = $raw | ConvertFrom-Json
    $check = @($pages | ForEach-Object { $_.check_runs } | Where-Object {
        $_.name -eq 'main-protection' -and $_.head_sha -eq $HeadSha -and $_.app.id -eq 15368
    } | Sort-Object id -Descending | Select-Object -First 1)
    if ($check.Count -eq 1 -and $check[0].status -eq 'completed') {
        if ($check[0].conclusion -ne 'success') { throw 'main-protection CI did not succeed; merging is blocked.' }
        Write-Output 'PASS: GitHub Actions main-protection succeeded on the exact published commit.'
        return
    }
    if ([DateTime]::UtcNow -ge $deadline) { throw 'Timed out waiting for main-protection CI. Inspect the PR checks, then rerun Publish.' }
    Start-Sleep -Seconds 5
} while ($true)
