param(
    [switch]$Quick,
    [switch]$Full,
    [switch]$SaveReport,
    [switch]$RealWindows,
    [switch]$RealBrowser,
    [switch]$RealOCR,
    [switch]$ExecuteFixtureActions
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $PythonExe)) {
    Write-Error "Virtual environment python not found at $PythonExe"
    exit 2
}

$ArgsList = @("-m", "scripts.screen_quality_gate", "--json")
if ($Quick) { $ArgsList += "--quick" } else { $ArgsList += "--full" }
if ($SaveReport) { $ArgsList += "--save-report" }

& $PythonExe @ArgsList
$GateExit = $LASTEXITCODE
exit $GateExit
