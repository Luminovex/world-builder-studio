param(
    [Parameter(Mandatory=$true)][string]$Godot,
    [Parameter(Mandatory=$true)][string]$Template,
    [string]$Korea
)
$ErrorActionPreference="Stop"
$base=Split-Path $PSScriptRoot
$dist=Join-Path $base "dist"
$stage=Join-Path $dist ("stage-"+[Guid]::NewGuid().ToString("N"))
New-Item $stage -ItemType Directory -Force | Out-Null
foreach ($name in "project.godot","export_presets.cfg","grid.gd","main.gd","output.gd","main.tscn","map-credits.txt") {
    Copy-Item -LiteralPath "$base/godot/$name" -Destination $stage
}
Copy-Item -LiteralPath "$base/LICENSE" -Destination "$stage/studio-license.txt"
Copy-Item -LiteralPath $Template -Destination "$stage/windows_release_x86_64.exe"
if ($Korea) {
    Copy-Item -LiteralPath $Korea -Destination "$stage/korea.wbs"
}
& $Godot --headless --path $stage --import
if ($LASTEXITCODE) { throw "Godot import failed" }
& $Godot --headless --path $stage --export-release "Windows Desktop" "$dist/WorldBuilderStudio.exe"
if ($LASTEXITCODE) { throw "Godot export failed" }
Get-FileHash "$dist/WorldBuilderStudio.exe"
