<#
.SYNOPSIS
    Run JARVIS Lite Phase 01 Foundation Quality Gate using .venv.
#>
[CmdletBinding()]
param(
    [switch]$Quick,
    [switch]$Full,
    [switch]$SaveReport,
    [switch]$VerboseOutput
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "[FAILED] Virtual environment not found at $VenvPython" -ForegroundColor Red
    exit 1
}

$ArgsList = @("-m", "scripts.foundation_quality_gate")
if ($Full) { $ArgsList += "--full" } else { $ArgsList += "--quick" }
if ($SaveReport) { $ArgsList += "--save-report" }
if ($VerboseOutput) { $ArgsList += "--verbose" }

Push-Location $ProjectRoot
try {
    & $VenvPython @ArgsList
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
