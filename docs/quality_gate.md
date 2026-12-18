# JARVIS Lite Foundation Quality Gate

## Gates
1. `gate_01_runtime`: Python 3.14 x64, Windows x64, `.venv`, required foundation files.
2. `gate_02_dependencies`: `pip check` dependency consistency.
3. `gate_03_hardware`: Live hardware audit collectors.
4. `gate_04_configuration`: Schema, validation, and effective profile resolution.
5. `gate_05_tests`: Full `pytest` suite execution (`--full` mode).
6. `gate_06_commands`: Supported, unknown, and `NOT_IMPLEMENTED` command routing.
7. `gate_07_security`: Prohibited config flags and command execution boundaries.
8. `gate_08_privacy`: Log control-character sanitization and sensitive-field redaction.
9. `gate_09_offline`: Python-level outbound socket denial verification.
10. `gate_10_performance`: Quick benchmark and bounded storage audit (advisory).
11. `gate_11_windows_smoke`: Windows x64 runtime and Tkinter smoke verification.
12. `gate_12_docs`: Required documentation presence.

## Overall Readiness & Exit Codes
- `READY` (`0`): All mandatory gates pass with no warnings.
- `READY_WITH_WARNINGS` (`0`): All mandatory gates pass; advisory warnings remain.
- `NOT_READY` (`1`): One or more mandatory gates failed or blocked.
- `VERIFICATION_PENDING` (`3`): Mandatory gates skipped (e.g., `--quick` mode).
- Execution error (`2`), Interrupted (`130`).

## Commands
```powershell
.\scripts\run_quality_checks.ps1 -Quick
.\scripts\run_quality_checks.ps1 -Full -SaveReport
.\.venv\Scripts\python.exe -m scripts.foundation_quality_gate --full --json
```
