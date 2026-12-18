# Screenshot Capture Architecture (Phase 08, Part 8.3)

## Overview
JARVIS Lite Part 8.3 provides **explicitly authorized, foreground-window-scoped, memory-only** screenshot capture via `PillowScreenCaptureProvider` (`jarvis_lite/vision/visual/capture_backend.py`) and `admit_capture_request` (`jarvis_lite/vision/visual/capture_admission.py`).

## Security & Scope Rules
- Disabled by default (`[screen.capture].enabled = false`).
- **No full-desktop capture** (`allow_full_desktop = false`).
- **No background or continuous capture** (`allow_background_capture = false`, `continuous_capture = false`).
- **No disk persistence** (`save_screenshots = false`).
- Rejects protected/sensitive targets (`PROTECTED_TARGET`), non-visible windows (`WINDOW_NOT_VISIBLE`), and out-of-bounds regions (`REGION_INVALID`).
- Re-verifies target HWND, PID, identity fingerprint, and bounds after acquisition (`TARGET_CHANGED` if moved/switched).

## Inspection CLI
```powershell
.\.venv\Scripts\python.exe -m scripts.inspect_capture --status --limits --policies --json
```
