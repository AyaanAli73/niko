# Phase 01, Part 1.4 — Typed Command Shell

## Summary
Implements the UI-independent command pipeline (`jarvis_lite/commands/`), temporary in-memory session manager (`jarvis_lite/session/`), lifecycle orchestrator (`jarvis_lite/core/application.py`), terminal shell & CLI (`jarvis_lite/interface/`, `jarvis_lite/__main__.py`, `scripts/jarvis_cli.py`), and `[shell]` config section.

## Launch Commands
```powershell
# Interactive typed shell
.\.venv\Scripts\python.exe -m jarvis_lite

# Secondary entry point
.\.venv\Scripts\python.exe -m scripts.jarvis_cli

# One-shot command & JSON output
.\.venv\Scripts\python.exe -m jarvis_lite --command "ram" --json
.\.venv\Scripts\python.exe -m jarvis_lite --list-commands
```

## Exit Codes
- `0`: Successful execution or normal session exit
- `1`: Command failed, unknown, invalid input, or not implemented
- `2`: Invalid CLI usage or initialization failure
- `130`: Interrupted one-shot execution
