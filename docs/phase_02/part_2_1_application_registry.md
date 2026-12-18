# Phase 02, Part 2.1 — Application Registry & Safe Application Launching

## Summary
Implements `niko/tools/application_registry/`, `niko/tools/apps.py`, `niko/commands/handlers/applications.py`, and `scripts/inspect_applications.py` using Python 3.14.4 standard library (`winreg`, `ctypes`, `subprocess`, `pathlib`) and existing `psutil`.

## Commands
```powershell
.\.venv\Scripts\python.exe -m scripts.inspect_applications --list-available
.\.venv\Scripts\python.exe -m niko --command "apps --available"
.\.venv\Scripts\python.exe -m niko --command "open notepad --dry-run" --json
.\.venv\Scripts\python.exe -m niko --command "open notepad"
```
