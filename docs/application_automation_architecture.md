# Application Automation Architecture (Phase 02, Part 2.1)

## Pipeline
`User Input` → `CommandService` (normalize, parse, route, validate) → `apps.open` / `apps.list` / `apps.info` / `apps.status` → `ApplicationToolService` (`jarvis_lite/tools/apps.py`) → `ApplicationResolver` → `ApplicationRegistry` & `ApplicationDiscoverer` → `validate_executable_target` → `ApplicationLauncher` → `LaunchVerifier` (`psutil` + `ctypes` Win32 `EnumWindows`).

## Security Boundaries
- User text never reaches `shell=True`, `cmd.exe`, or `powershell.exe`.
- Executables must be absolute existing `.exe` files matching the registered definition's `expected_executable_names` and outside the current working directory.
- Scripts (`.bat`, `.cmd`, `.ps1`, `.vbs`, `.js`, `.msi`), UNC network paths, and URLs are rejected.
- Negated (`Don't open Chrome`, `Chrome mat kholo`, `क्रोम मत खोलो`) and compound (`Open Chrome and search YouTube`) requests never spawn processes.
