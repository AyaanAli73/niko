# Phase 01, Part 1.5 — Comprehensive Testing, Benchmarking & Foundation Quality Gate

## Overview
Part 1.5 establishes a layered testing architecture (unit, integration, E2E subprocess, security/privacy/offline, Windows smoke), a foundation benchmark utility (`scripts/benchmark_foundation.py`), a 12-gate quality runner (`scripts/foundation_quality_gate.py`), and a PowerShell runner (`scripts/run_quality_checks.ps1`).

## Commands
```powershell
# Run full test suite
.\scripts\run_tests.ps1 -Suite all -VerboseOutput

# Run foundation benchmark
.\.venv\Scripts\python.exe -m scripts.benchmark_foundation --standard --save-report

# Run quick vs full quality gate
.\scripts\run_quality_checks.ps1 -Quick
.\scripts\run_quality_checks.ps1 -Full -SaveReport
```
