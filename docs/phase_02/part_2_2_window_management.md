# Phase 02, Part 2.2 — Windows Window Management

## Summary
Implements `niko/tools/windows_native/` (`window_api.py`, `monitor_api.py`), `niko/tools/window_management/` (`models.py`, `errors.py`, `monitors.py`, `discovery.py`, `resolver.py`, `validation.py`, `positioning.py`, `confirmation.py`, `verification.py`, `controller.py`), `niko/tools/windows.py`, `niko/commands/handlers/windows.py`, and `scripts/inspect_windows.py` using Python 3.14.4 `ctypes` and existing `psutil`.

## Commands
```powershell
.\.venv\Scripts\python.exe -m scripts.inspect_windows --monitors
.\.venv\Scripts\python.exe -m scripts.inspect_windows --active
.\.venv\Scripts\python.exe -m scripts.inspect_windows
.\.venv\Scripts\python.exe -m niko --command "minimize notepad --dry-run" --json
```
