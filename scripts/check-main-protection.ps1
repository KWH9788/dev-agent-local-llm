[CmdletBinding()]
param([Parameter(Mandatory)][string]$Repository)
$ErrorActionPreference = 'Stop'
if ($Repository -notmatch '^[^/]+/[^/]+$') { throw 'Repository must be owner/name.' }
# Run in CI with the dedicated Administration:read App installation token.
$raw = & gh api "repos/$Repository/branches/main/protection"
if ($LASTEXITCODE -ne 0) { throw 'Cannot read main protection. Check App installation and authentication; merging is blocked.' }
$rule = $raw | ConvertFrom-Json
if ($null -eq $rule -or $rule.enforce_admins.enabled -ne $true -or
    $rule.required_status_checks.strict -ne $true -or $null -eq $rule.required_pull_request_reviews -or
    $rule.allow_force_pushes.enabled -ne $false -or $rule.allow_deletions.enabled -ne $false) {
    throw 'main protection is incomplete.'
}
$required = @('decision-structure', 'whitespace', 'foundation-runtime', 'interview-runtime', 'main-protection', 'required-checks')
foreach ($check in $required) {
    if (-not @($rule.required_status_checks.checks | Where-Object { $_.context -eq $check -and $_.app_id -eq 15368 }).Count) {
        throw "Missing GitHub Actions required check: $check"
    }
}
Write-Output 'PASS: main protection and all six GitHub Actions required checks verified.'
