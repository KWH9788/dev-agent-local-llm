[CmdletBinding()]
param([Parameter(Mandatory)][string]$Repository)
$ErrorActionPreference = 'Stop'
if ($Repository -notmatch '^[^/]+/[^/]+$') { throw 'Repository must be owner/name.' }
$owner, $name = $Repository -split '/'
# Resolve the rule actually applied to main, including wildcard rules. Unlike the
# REST protection endpoint, this query works with a contents-read Actions token.
$query = @'
query($owner:String!,$name:String!,$ref:String!) {
  repository(owner:$owner,name:$name) {
    ref(qualifiedName:$ref) {
      branchProtectionRule {
        isAdminEnforced requiresStrictStatusChecks requiresStatusChecks
        requiresApprovingReviews allowsForcePushes allowsDeletions
        requiredStatusChecks { context app { databaseId } }
      }
    }
  }
}
'@
$raw = & gh api graphql -f "query=$query" -f "owner=$owner" -f "name=$name" -f 'ref=refs/heads/main'
if ($LASTEXITCODE -ne 0) { throw 'Cannot read main protection. Check GitHub authentication and connectivity; merging is blocked.' }
$response = $raw | ConvertFrom-Json
if ($response.errors) { throw 'GraphQL returned errors; merging is blocked.' }
$rule = $response.data.repository.ref.branchProtectionRule
if ($null -eq $rule -or $rule.isAdminEnforced -ne $true -or
    $rule.requiresStrictStatusChecks -ne $true -or $rule.requiresStatusChecks -ne $true -or
    $rule.requiresApprovingReviews -ne $true -or $rule.allowsForcePushes -ne $false -or
    $rule.allowsDeletions -ne $false) { throw 'main protection is incomplete.' }
$required = @('decision-structure', 'whitespace', 'foundation-runtime', 'interview-runtime', 'required-checks')
foreach ($check in $required) {
    if (-not @($rule.requiredStatusChecks | Where-Object { $_.context -eq $check -and $_.app.databaseId -eq 15368 }).Count) {
        throw "Missing GitHub Actions required check: $check"
    }
}
Write-Output 'PASS: main protection and all five GitHub Actions required checks verified.'
