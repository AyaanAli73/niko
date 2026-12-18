# Phase 02, Part 2.1 — Application Registry & Safe Application Launching

## Summary
Implements `jarvis_lite/tools/application_registry/`, `jarvis_lite/tools/apps.py`, `jarvis_lite/commands/handlers/applications.py`, and `scripts/inspect_applications.py` using Python 3.14.4 standard library (`winreg`, `ctypes`, `subprocess`, `pathlib`) and existing `psutil`.

## Commands
```powershell
.\.venv\Scripts\python.exe -m scripts.inspect_applications --list-available
.\.venv\Scripts\python.exe -m jarvis_lite --command "apps --available"
.\.venv\Scripts\python.exe -m jarvis_lite --command "open notepad --dry-run" --json
.\.venv\Scripts\python.exe -m jarvis_lite --command "open notepad"
```
