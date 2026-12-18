param(
    [switch]$Quick,
    [switch]$Full,
    [switch]$SaveReport,
    [switch]$Json
)

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectRoot = Split-Path -Parent $scriptDir
$venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Error "Virtual environment Python not found at '$venvPython'. Run .\scripts\bootstrap.ps1 first."
    exit 2
}

$argsList = @("-m", "scripts.file_workflow_quality_gate")
if ($Full) {
    $argsList += "--full"
} else {
    $argsList += "--quick"
}
if ($SaveReport) {
    $argsList += "--save-report"
}
if ($Json) {
    $argsList += "--json"
}

Push-Location -LiteralPath $projectRoot
try {
    & $venvPython @argsList
    $exitCode = $LASTEXITCODE
} finally {
    Pop-Location
}

exit $exitCode
