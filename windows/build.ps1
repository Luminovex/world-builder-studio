param([string]$Python = "python")
$ErrorActionPreference = "Stop"
Push-Location (Split-Path $PSScriptRoot)
try {
    & $Python windows\payload.py
    if ($LASTEXITCODE) { throw "Payload failed" }
    $compiler = Join-Path $env:WINDIR "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    & $compiler /nologo /target:winexe /platform:x64 /optimize+ /win32icon:windows\studio.ico /resource:dist\studio.zip,studio.zip /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll /reference:System.Windows.Forms.dll /out:dist\WorldBuilderStudio.exe windows\Launcher.cs
    if ($LASTEXITCODE) { throw "Compilation failed" }
    Get-FileHash dist\WorldBuilderStudio.exe
} finally { Pop-Location }
