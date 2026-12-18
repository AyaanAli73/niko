# Phase 01, Part 1.3 — Configuration, Resource Budgets, Logging & Diagnostics

## Implemented Components
- `jarvis_lite/config/`: `errors.py`, `schema.py`, `defaults.py`, `profiles.py`, `paths.py`, `loader.py`, `validator.py`, `manager.py`.
- `jarvis_lite/core/`: `logging_setup.py`, `resource_budget.py`, `health.py`.
- `config/`: `config.example.toml`, `config.toml`.
- `scripts/`: `check_config.py`, `doctor.py`.

## Commands
```powershell
.\.venv\Scripts\python.exe -m scripts.check_config --init
.\.venv\Scripts\python.exe -m scripts.check_config --validate
.\.venv\Scripts\python.exe -m scripts.check_config --show-effective
.\.venv\Scripts\python.exe -m scripts.doctor --verbose
.\.venv\Scripts\python.exe -m scripts.doctor --resources
.\.venv\Scripts\python.exe -m scripts.doctor --json
```
