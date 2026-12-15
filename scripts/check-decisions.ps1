param([string]$RepositoryRoot = (Split-Path -Parent $PSScriptRoot))
$ErrorActionPreference = 'Stop'
$failures = [System.Collections.Generic.List[string]]::new()
$required = @('AGENTS.md', 'docs/planning/core-decisions.md', 'docs/planning/interview-decisions.md', 'docs/implementation/TEMPLATE.md')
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
foreach ($relative in @('AGENTS.md', 'docs/planning/research-principles.md', 'docs/planning/core-decisions.md', 'docs/planning/next-week-roadmap.md')) {
    $path = Join-Path $RepositoryRoot $relative
    foreach ($id in @('RESEARCH-001', 'CORE-005')) {
        if (-not (Test-Path -LiteralPath $path -PathType Leaf) -or
            (Get-Content -LiteralPath $path -Raw -Encoding UTF8) -notmatch "\b$id\b") {
            $failures.Add("Missing decision $id or file: $relative")
        }
    }
}
$records = Join-Path $RepositoryRoot 'docs/implementation'
$templatePath = Join-Path $records 'TEMPLATE.md'
$headings = @()
if (Test-Path -LiteralPath $templatePath -PathType Leaf) {
    $template = Get-Content -LiteralPath $templatePath -Raw -Encoding UTF8
    $headings = @([regex]::Matches($template, '(?m)^## [^\r\n]+') | ForEach-Object { $_.Value.TrimEnd() })
    if ($headings.Count -ne 4) { $failures.Add('Template must contain four review sections') }
}
if (Test-Path -LiteralPath $records -PathType Container) {
    foreach ($file in Get-ChildItem -LiteralPath $records -Filter '*.md' -File -Recurse) {
        if ($file.Name -in @('TEMPLATE.md', 'README.md')) { continue }
        $content = Get-Content -LiteralPath $file.FullName -Raw -Encoding UTF8
        if ($content -notmatch '\bCORE-00[1-7]\b') { $failures.Add("No decision reference: $($file.Name)") }
        foreach ($heading in $headings) {
            if ($content -notmatch ('(?m)^' + [regex]::Escape($heading) + '\s*$')) {
                $failures.Add("Missing section '$heading': $($file.Name)")
            }
        }
    }
}
if ($failures.Count -gt 0) {
    foreach ($failure in $failures) { Write-Output "FAIL: $failure" }
    exit 1
}
Write-Output 'PASS: decision documentation structure. Runtime compliance is not checked.'
