param([string]$RepositoryRoot = (Split-Path -Parent $PSScriptRoot))
$ErrorActionPreference = 'Stop'
$failures = [System.Collections.Generic.List[string]]::new()

$required = @(
    'AGENTS.md',
    'docs/planning/core-decisions.md',
    'docs/planning/interview-decisions.md',
    'docs/planning/next-week-roadmap.md',
    'docs/architecture/repository-map.md'
)
foreach ($relative in $required) {
    if (-not (Test-Path -LiteralPath (Join-Path $RepositoryRoot $relative) -PathType Leaf)) {
        $failures.Add("Missing required file: $relative")
    }
}

foreach ($relative in @('AGENTS.md', 'docs/planning/core-decisions.md')) {
    $path = Join-Path $RepositoryRoot $relative
    if (Test-Path -LiteralPath $path -PathType Leaf) {
        $content = Get-Content -LiteralPath $path -Raw -Encoding UTF8
        foreach ($number in 1..7) {
            $id = 'CORE-{0:D3}' -f $number
            if ($content -notmatch "\b$id\b") { $failures.Add("Missing decision $id in $relative") }
        }
    }
}

foreach ($relative in @('AGENTS.md', 'docs/planning/core-decisions.md', 'docs/planning/next-week-roadmap.md')) {
    $path = Join-Path $RepositoryRoot $relative
    if (-not (Test-Path -LiteralPath $path -PathType Leaf) -or
        (Get-Content -LiteralPath $path -Raw -Encoding UTF8) -notmatch '\bCORE-005\b') {
        $failures.Add("Missing decision CORE-005 or file: $relative")
    }
}

if ($failures.Count -gt 0) {
    foreach ($failure in $failures) { Write-Output "FAIL: $failure" }
    exit 1
}

$guardrailsScript = Join-Path $RepositoryRoot 'scripts/check-guardrails.py'
if (Test-Path -LiteralPath $guardrailsScript -PathType Leaf) {
    $pythonCmd = $null
    foreach ($candidate in @('python3', 'python')) {
        $found = Get-Command $candidate -ErrorAction SilentlyContinue
        if ($found) {
            try {
                & $found.Source --version *> $null
                if ($LASTEXITCODE -eq 0) {
                    $pythonCmd = $found.Source
                    break
                }
            } catch {
                continue
            }
        }
    }
    if (-not $pythonCmd) {
        Write-Output 'FAIL: python3/python is required to run scripts/check-guardrails.py'
        exit 1
    }
    & $pythonCmd $guardrailsScript --root $RepositoryRoot
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Output 'PASS: decision invariants and mechanical guardrails.'
