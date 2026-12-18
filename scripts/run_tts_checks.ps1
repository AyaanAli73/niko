[CmdletBinding()]
param(
    [switch]$Quick,
    [switch]$Full,
    [switch]$SaveReport,
    [switch]$RealProvider,
    [switch]$EvaluateOptional
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    Write-Error "Project virtual environment python not found at: $PythonExe"
    exit 2
}

Push-Location $ProjectRoot
try {
    $GateArgs = @("-m", "scripts.tts_quality_gate", "--json")
    if ($Full) { $GateArgs += "--full" } else { $GateArgs += "--quick" }
    if ($SaveReport) { $GateArgs += "--save-report" }
    if ($RealProvider) { $GateArgs += "--real-provider" }

    & $PythonExe @GateArgs
    $Code = $LASTEXITCODE
    if ($EvaluateOptional) {
        & $PythonExe -m scripts.prepare_piper_model --plan --json
    }
    exit $Code
}
finally {
    Pop-Location
}
