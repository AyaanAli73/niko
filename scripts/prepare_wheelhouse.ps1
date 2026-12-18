<#
.SYNOPSIS
    Download compatible binary wheels for offline installation of JARVIS Lite.
#>
[CmdletBinding()]
param(
    [switch]$Development,
    [string]$OutputDir = ".\wheelhouse"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$PyExe = if (Test-Path $VenvPython) { $VenvPython } else { "py" }
$PyArgs = if (Test-Path $VenvPython) { @() } else { @("-3.14") }

$ReqFile = if ($Development) {
    Join-Path $ProjectRoot "requirements\development.txt"
} else {
    Join-Path $ProjectRoot "requirements\base.txt"
}

$DestPath = if ([System.IO.Path]::IsPathRooted($OutputDir)) { $OutputDir } else { Join-Path $ProjectRoot $OutputDir }
New-Item -ItemType Directory -Force -Path $DestPath | Out-Null

Write-Host "Downloading binary wheels for $ReqFile -> $DestPath ..."
& $PyExe @PyArgs -m pip download --only-binary=:all: --dest "$DestPath" -r "$ReqFile"
if ($LASTEXITCODE -ne 0) {
    Write-Host "[FAILED] Wheel download failed." -ForegroundColor Red
    exit 1
}

Write-Host "[PASS] Wheelhouse prepared at $DestPath"
exit 0
