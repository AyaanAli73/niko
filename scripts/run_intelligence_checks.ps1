param(
    [switch]$Quick,
    [switch]$Full,
    [switch]$SaveReport,
    [switch]$RealModel
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $VenvPython)) {
    Write-Error "Virtual environment Python not found at '$VenvPython'."
    exit 2
}

$ArgsList = @("-m", "scripts.intelligence_quality_gate")
if ($Full) {
    $ArgsList += "--full"
} else {
    $ArgsList += "--quick"
}
if ($RealModel) {
    $ArgsList += "--real-model"
}
if ($SaveReport) {
    $ArgsList += "--save-report"
}

Push-Location -LiteralPath $ProjectRoot
try {
    & $VenvPython @ArgsList
    $Code = $LASTEXITCODE
    exit $Code
} finally {
    Pop-Location
}
