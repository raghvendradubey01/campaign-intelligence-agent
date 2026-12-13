$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$LogPath = Join-Path $Root "log.txt"
$TraceZip = Join-Path $Root "agent-trace.zip"
$Stage = Join-Path $Root "chat-transcript-stage"
$OutputZip = Join-Path $Root "chat_transcript.zip"

foreach ($Path in @($LogPath, $TraceZip)) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "Required transcript artifact is missing: $Path"
    }
}

Add-Type -AssemblyName System.IO.Compression.FileSystem
$TraceArchive = [System.IO.Compression.ZipFile]::OpenRead($TraceZip)
try {
    if ($TraceArchive.Entries.Count -eq 0) {
        throw "agent-trace.zip is empty."
    }
}
finally {
    $TraceArchive.Dispose()
}

if (Test-Path -LiteralPath $Stage) {
    Remove-Item -LiteralPath $Stage -Recurse -Force
}
New-Item -ItemType Directory -Path $Stage | Out-Null
Copy-Item -LiteralPath $LogPath -Destination $Stage
Copy-Item -LiteralPath $TraceZip -Destination $Stage

if (Test-Path -LiteralPath $OutputZip) {
    Remove-Item -LiteralPath $OutputZip -Force
}
Compress-Archive -Path (Join-Path $Stage "*") -DestinationPath $OutputZip -Force

$Archive = [System.IO.Compression.ZipFile]::OpenRead($OutputZip)
try {
    $Names = @($Archive.Entries | ForEach-Object { $_.FullName })
    if ($Names.Count -ne 2 -or $Names -notcontains "log.txt" -or $Names -notcontains "agent-trace.zip") {
        throw "chat_transcript.zip must contain exactly log.txt and agent-trace.zip at its root."
    }
    Write-Host "chat_transcript.zip created and verified: $OutputZip"
}
finally {
    $Archive.Dispose()
}
