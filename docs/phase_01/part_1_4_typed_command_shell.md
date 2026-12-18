# Phase 01, Part 1.4 — Typed Command Shell

## Summary
Implements the UI-independent command pipeline (`niko/commands/`), temporary in-memory session manager (`niko/session/`), lifecycle orchestrator (`niko/core/application.py`), terminal shell & CLI (`niko/interface/`, `niko/__main__.py`, `scripts/niko_cli.py`), and `[shell]` config section.

## Launch Commands
```powershell
# Interactive typed shell
.\.venv\Scripts\python.exe -m niko

# Secondary entry point
.\.venv\Scripts\python.exe -m scripts.niko_cli

# One-shot command & JSON output
.\.venv\Scripts\python.exe -m niko --command "ram" --json
.\.venv\Scripts\python.exe -m niko --list-commands
```

## Exit Codes
- `0`: Successful execution or normal session exit
- `1`: Command failed, unknown, invalid input, or not implemented
- `2`: Invalid CLI usage or initialization failure
- `130`: Interrupted one-shot execution
