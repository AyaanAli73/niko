[CmdletBinding()]
param(
    [switch]$Quick,
    [switch]$Full,
    [switch]$SaveReport,
    [switch]$RealModel,
    [switch]$RealDevice,
    [switch]$EvaluateOptional
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Project virtual environment interpreter not found at '$PythonExe'."
    exit 2
}

$ArgsList = @("-m", "scripts.voice_quality_gate", "--json")
if ($Full) { $ArgsList += "--full" } else { $ArgsList += "--quick" }
if ($SaveReport) { $ArgsList += "--save-report" }
if ($RealModel) { $ArgsList += "--real-model" }
if ($RealDevice) { $ArgsList += "--real-device" }
if ($EvaluateOptional) { $ArgsList += "--evaluate-optional" }

Push-Location $ProjectRoot
try {
    & $PythonExe @ArgsList
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
