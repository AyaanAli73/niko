param(
    [switch]$Quick,
    [switch]$Full,
    [switch]$SaveReport,
    [switch]$Json
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $PythonExe)) {
    Write-Error "Project virtual environment interpreter not found at: $PythonExe"
    exit 1
}

$ArgsList = @("-m", "scripts.automation_quality_gate")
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

Push-Location -LiteralPath $RepoRoot
try {
    & $PythonExe @ArgsList
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
