# JARVIS Lite Troubleshooting Guide

- **Missing `config/config.toml`**: Run `.\.venv\Scripts\python.exe -m scripts.check_config --init` to copy `config/config.example.toml` without overwriting existing files.
- **Invalid TOML syntax**: Run `.\.venv\Scripts\python.exe -m scripts.check_config --validate` to locate the syntax error; edit `config/config.toml` or `config/config.local.toml` directly (files are never auto-overwritten).
- **Unsupported `schema_version`**: Ensure `schema_version = 1` is at the top of your TOML file.
- **Missing `.venv` or `psutil`**: Run `.\scripts\bootstrap.ps1 -Development`.
- **Low RAM / High Memory Pressure**: Switch `performance.profile = "ultra_lite"` in `config/config.local.toml` and close unnecessary browser tabs.
- **Logging permission failure**: Ensure `logs/` inside the project directory is writable; JARVIS Lite automatically falls back to console logging if file logging fails.
- **Foundation health check**: Run `.\.venv\Scripts\python.exe -m scripts.doctor --verbose`.
