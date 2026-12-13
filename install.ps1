param(
    [ValidateSet("antigravity", "claude", "codex", "cursor")]
    [string]$Target = "antigravity"
)

$ErrorActionPreference = "Stop"

$SkillName = "timeprism"
$SourceDir = Split-Path -Parent $MyInvocation.MyCommand.Path

switch ($Target) {
    "antigravity" { $DestBase = Join-Path $HOME ".gemini\config\skills" }
    "claude"      { $DestBase = Join-Path $HOME ".claude\skills" }
    "codex"       { $DestBase = Join-Path $HOME ".codex\skills" }
    "cursor"      { $DestBase = Join-Path $HOME ".cursor\skills" }
}

$DestDir = Join-Path $DestBase $SkillName
New-Item -ItemType Directory -Force -Path $DestDir | Out-Null

$ItemsToCopy = @("SKILL.md", "LICENSE", "NOTICE", "requirements.txt", "scripts", "references", "examples")
foreach ($Item in $ItemsToCopy) {
    $Src = Join-Path $SourceDir $Item
    if (Test-Path $Src) {
        $Dst = Join-Path $DestDir $Item
        if (Test-Path $Dst) {
            Remove-Item -Recurse -Force $Dst
        }
        Copy-Item -Recurse -Force $Src $Dst
    }
}

Get-ChildItem -Path $DestDir -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force

Write-Host "Installed $SkillName to $DestDir"
