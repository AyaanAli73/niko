# JARVIS Lite Testing Strategy

## Layered Test Architecture
- **Unit Tests** (`tests/test_*.py`): Isolated function, contract, and deterministic rule verification using mocks/temp dirs.
- **Integration Tests** (`tests/integration/`): Real multi-component foundation interactions (config + profiles, command service + handlers, logging + privacy, lifecycle).
- **End-to-End CLI Tests** (`tests/e2e/`): Controlled subprocess execution of `python -m jarvis_lite`.
- **Security & Privacy Tests** (`tests/security/`): Command execution boundaries, configuration security policies, log redaction, and Python-level offline socket denial.
- **Windows Smoke Tests** (`tests/smoke/`): Real Windows 10/11 x64 hardware invariants and Tkinter root window smoke checks.

## Pytest Markers (`pyproject.toml`)
`unit`, `integration`, `e2e`, `security`, `smoke`, `windows`, `performance`, `slow` (`--strict-markers` enforced).

## Running Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -m integration -v
.\.venv\Scripts\python.exe -m pytest -m security -v
.\.venv\Scripts\python.exe -m pytest -m e2e -v
.\.venv\Scripts\python.exe -m pytest -m windows -v
.\scripts\run_tests.ps1 -Suite all -VerboseOutput
```
