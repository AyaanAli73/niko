[CmdletBinding()]
param(
    [switch]$Quick,
    [switch]$Full,
    [switch]$SaveReport,
    [switch]$Json
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $VenvPython)) {
    Write-Error "Virtual environment Python not found at '$VenvPython'. Run scripts\bootstrap.ps1 first."
    exit 2
}

$ArgsList = @("-m", "scripts.browser_quality_gate")
if ($Full) {
    $ArgsList += "--full"
} else {
    $ArgsList += "--quick"
}
if ($SaveReport) {
    $ArgsList += "--save-report"
}
if ($Json) {
    $ArgsList += "--json"
}

Push-Location -LiteralPath $ProjectRoot
try {
    & $VenvPython @ArgsList
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
