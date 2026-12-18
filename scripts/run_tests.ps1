<#
.SYNOPSIS
    Run JARVIS Lite automated tests using the project virtual environment.
#>
[CmdletBinding()]
param(
    [ValidateSet("all", "foundation", "audit")]
    [string]$Suite = "all",
    [switch]$VerboseOutput
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "[FAILED] Virtual environment not found at $VenvPython" -ForegroundColor Red
    Write-Host "Run .\scripts\bootstrap.ps1 -Development first."
    exit 1
}

$null = & $VenvPython -m pytest --version 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[FAILED] pytest is not installed in .venv." -ForegroundColor Red
    Write-Host "Install development dependencies: .\.venv\Scripts\python.exe -m pip install -r requirements\development.txt"
    exit 1
}

$Targets = switch ($Suite) {
    "audit" { @("tests\test_hardware.py", "tests\test_profile_selector.py", "tests\test_report.py", "tests\test_audit.py") }
    "foundation" { @("tests\test_environment.py", "tests\test_project_metadata.py") }
    default { @("tests") }
}

$PytestArgs = @("-m", "pytest") + $Targets
if ($VerboseOutput) {
    $PytestArgs += "-v"
}

Push-Location $ProjectRoot
try {
    & $VenvPython @PytestArgs
    $Code = $LASTEXITCODE
    if ($Code -eq 0) {
        Write-Host "[PASS] Test suite '$Suite' passed." -ForegroundColor Green
    } else {
        Write-Host "[FAILED] Test suite '$Suite' failed with exit code $Code." -ForegroundColor Red
    }
    exit $Code
} finally {
    Pop-Location
}
