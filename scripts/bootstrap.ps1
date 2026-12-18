<#
.SYNOPSIS
    Idempotent Windows development environment bootstrap for JARVIS Lite (Phase 01, Part 1.2).
.DESCRIPTION
    Validates Python 3.14 x64 (via -PythonPath, existing .venv, py.exe, or python.exe),
    creates or reuses .venv, installs requested dependencies (online or offline via -Wheelhouse),
    runs pip check, and runs scripts.verify_environment.
#>
[CmdletBinding()]
param(
    [switch]$CheckOnly,
    [switch]$Development,
    [switch]$Offline,
    [string]$Wheelhouse = ".\wheelhouse",
    [string]$PythonPath = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvDir = Join-Path $ProjectRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

function Test-Python314x64 {
    param(
        [Parameter(Mandatory = $true)][string]$Exe,
        [string[]]$PrefixArgs = @()
    )
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $checkCode = "import sys, struct; sys.exit(0 if sys.version_info[:2] == (3, 14) and struct.calcsize('P') * 8 == 64 else 1)"
        $allArgs = $PrefixArgs + @("-c", $checkCode)
        $null = & $Exe @allArgs 2>$null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    } finally {
        $ErrorActionPreference = $prevEap
    }
}

Write-Host "=============================================="
Write-Host "      JARVIS LITE - ENVIRONMENT SETUP"
Write-Host "         PHASE 01 | PART 1.2"
Write-Host "=============================================="
Write-Host "Project Root : $ProjectRoot"

# 1. Detect Python 3.14 x64
$PyExe = $null
$PyPrefixArgs = @()

if ($PythonPath -ne "") {
    if ((Test-Path $PythonPath) -and (Test-Python314x64 -Exe $PythonPath)) {
        $PyExe = $PythonPath
    } else {
        Write-Host "[FAILED] Specified -PythonPath is missing or not Python 3.14 x64: $PythonPath" -ForegroundColor Red
        exit 1
    }
} elseif ((Test-Path $VenvPython) -and (Test-Python314x64 -Exe $VenvPython)) {
    $PyExe = $VenvPython
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    if (Test-Python314x64 -Exe "py" -PrefixArgs @("-3.14")) {
        $PyExe = "py"
        $PyPrefixArgs = @("-3.14")
    }
}

if (-not $PyExe -and (Get-Command python -ErrorAction SilentlyContinue)) {
    if (Test-Python314x64 -Exe "python") {
        $PyExe = "python"
    }
}

if (-not $PyExe) {
    Write-Host "[FAILED] No compatible Python 3.14 x64 runtime found." -ForegroundColor Red
    Write-Host "Checked: -PythonPath, existing .venv, py.exe (-3.14), and python.exe."
    Write-Host "Install Python 3.14 (64-bit) from https://www.python.org/downloads/ or pass -PythonPath <path_to_python.exe>."
    exit 1
}
Write-Host "[PASS] Python 3.14 x64 detected ($PyExe $($PyPrefixArgs -join ' '))."

if ($CheckOnly) {
    Write-Host "[SKIPPED] -CheckOnly specified; no environment or package changes made."
    if (Test-Path $VenvPython) {
        & $VenvPython -m scripts.verify_environment $(if ($Development) { "--development" })
        exit $LASTEXITCODE
    }
    exit 0
}

# 2. Create or reuse .venv
if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating virtual environment at $VenvDir ..."
    & $PyExe @PyPrefixArgs -m venv "$VenvDir"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[FAILED] Could not create virtual environment." -ForegroundColor Red
        exit 1
    }
    Write-Host "[PASS] Virtual environment created."
} else {
    if (-not (Test-Python314x64 -Exe $VenvPython)) {
        Write-Host "[FAILED] Existing .venv is incompatible (expected Python 3.14 x64)." -ForegroundColor Red
        Write-Host "Remove '$VenvDir' manually after backing up any needed data, then re-run."
        exit 1
    }
    Write-Host "[PASS] Existing compatible .venv reused."
}

# 3. Install dependencies
$ReqFile = if ($Development) {
    Join-Path $ProjectRoot "requirements\development.txt"
} else {
    Join-Path $ProjectRoot "requirements\base.txt"
}

if ($Offline) {
    $WheelhousePath = if ([System.IO.Path]::IsPathRooted($Wheelhouse)) { $Wheelhouse } else { Join-Path $ProjectRoot $Wheelhouse }
    if (-not (Test-Path $WheelhousePath)) {
        Write-Host "[FAILED] Offline wheelhouse not found: $WheelhousePath" -ForegroundColor Red
        exit 1
    }
    Write-Host "Installing dependencies offline from $WheelhousePath ..."
    & $VenvPython -m pip install --no-cache-dir --no-index --find-links "$WheelhousePath" -r "$ReqFile"
} else {
    Write-Host "Installing dependencies from $ReqFile (requires internet) ..."
    & $VenvPython -m pip install --no-cache-dir -r "$ReqFile"
}

if ($LASTEXITCODE -ne 0) {
    Write-Host "[FAILED] Dependency installation failed." -ForegroundColor Red
    exit 1
}

# 4. Dependency compatibility check
& $VenvPython -m pip check
if ($LASTEXITCODE -ne 0) {
    Write-Host "[FAILED] pip check reported dependency conflicts." -ForegroundColor Red
    exit 1
}

# 5. Verify environment
Push-Location $ProjectRoot
try {
    if ($Development) {
        & $VenvPython -m scripts.verify_environment --development
    } else {
        & $VenvPython -m scripts.verify_environment
    }
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
