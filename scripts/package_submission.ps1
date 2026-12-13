$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$OutputCsv = Join-Path $Root "output.csv"
$TraceFile = Join-Path $Root "code\agent_traces\scored_run.jsonl"
$Evaluation = Join-Path $Root "code\evaluation\evaluation.md"
$Usage = Join-Path $Root "code\evaluation\usage_report.md"
$Stage = Join-Path $Root "submission-stage"
$ZipPath = Join-Path $Root "code.zip"

foreach ($Path in @($OutputCsv, $TraceFile, $Evaluation, $Usage)) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "Required generated submission artifact is missing: $Path"
    }
}

$Rows = @(Import-Csv -LiteralPath $OutputCsv)
if ($Rows.Count -ne 500) {
    throw "output.csv must contain exactly 500 data rows; found $($Rows.Count)."
}
$UniqueCases = @($Rows | Select-Object -ExpandProperty case_id -Unique)
if ($UniqueCases.Count -ne 500) {
    throw "output.csv contains duplicate or missing case_id values."
}

$TraceLines = @(Get-Content -LiteralPath $TraceFile)
if ($TraceLines.Count -ne 500) {
    throw "Expected 500 per-case trace records; found $($TraceLines.Count)."
}
$TraceCases = foreach ($Line in $TraceLines) {
    $Trace = $Line | ConvertFrom-Json
    if (-not $Trace.case_id -or -not $Trace.steps) {
        throw "A trace record is missing case_id or decision steps."
    }
    $Trace.case_id
}
if (@($TraceCases | Select-Object -Unique).Count -ne 500) {
    throw "Trace file contains duplicate case IDs."
}

$EvaluationText = Get-Content -LiteralPath $Evaluation -Raw
$VerdictCount = ([regex]::Matches($EvaluationText, '(?m)^- \*\*[^\r\n]+ — (?:MECHANICAL_PASS|FAIL):')).Count
if ($VerdictCount -ne 500) {
    throw "evaluation.md must contain one verdict per scored case; found $VerdictCount."
}
$UsageText = Get-Content -LiteralPath $Usage -Raw
if ($UsageText -notmatch 'Scored requests in the run: 500') {
    throw "usage_report.md does not certify a 500-request run."
}

if (Test-Path -LiteralPath $Stage) {
    Remove-Item -LiteralPath $Stage -Recurse -Force
}
New-Item -ItemType Directory -Path $Stage | Out-Null
foreach ($Directory in @("code", "scripts", "tests")) {
    Copy-Item -LiteralPath (Join-Path $Root $Directory) -Destination $Stage -Recurse
}
Copy-Item -LiteralPath (Join-Path $Root "README.md") -Destination $Stage
Copy-Item -LiteralPath (Join-Path $Root "requirements.txt") -Destination $Stage

# Remove local caches and diagnostic-only reports from the staged archive.
Get-ChildItem -LiteralPath $Stage -Directory -Filter "__pycache__" -Recurse |
    Remove-Item -Recurse -Force
Get-ChildItem -LiteralPath $Stage -File -Filter "baseline*.md" -Recurse |
    Remove-Item -Force

if (Test-Path -LiteralPath $ZipPath) {
    Remove-Item -LiteralPath $ZipPath -Force
}
Compress-Archive -Path (Join-Path $Stage "*") -DestinationPath $ZipPath -Force

Add-Type -AssemblyName System.IO.Compression.FileSystem
$Archive = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
try {
    $Names = @($Archive.Entries | ForEach-Object { $_.FullName })
    foreach ($Required in @(
        "README.md",
        "requirements.txt",
        "code/main.py",
        "code/evaluation/main.py",
        "code/evaluation/evaluation.md",
        "code/evaluation/usage_report.md",
        "code/agent_traces/scored_run.jsonl"
    )) {
        if ($Names -notcontains $Required) {
            throw "code.zip is missing required entry: $Required"
        }
    }
    Write-Host "code.zip created and verified: $ZipPath"
    Write-Host "Archive entries: $($Names.Count)"
}
finally {
    $Archive.Dispose()
}
