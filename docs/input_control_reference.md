# JARVIS Lite — Input Control Reference (Phase 02, Part 2.3)

## 1. Overview
Part 2.3 implements bounded, offline, pure-Win32 mouse and keyboard automation via `ctypes` (`SendInput`, `GetCursorPos`, `SetCursorPos`, `GetAsyncKeyState`, `RegisterHotKey`) without adding external runtime dependencies or paid AI APIs.

## 2. Public Facades (`jarvis_lite/tools/`)
- **`MouseToolService`** (`jarvis_lite/tools/mouse_tools.py`):
  - `position()`: Read current cursor coordinates and containing monitor.
  - `move(x, y, *, target=None, coordinate_space=DESKTOP_ABSOLUTE, duration_seconds=None, dry_run=False)`
  - `move_relative(dx, dy, *, duration_seconds=None, dry_run=False)`
  - `click(*, button=MouseButton.LEFT, x=None, y=None, target=None, count=1, dry_run=False)`
  - `double_click(*, x=None, y=None, target=None, dry_run=False)`
  - `scroll(direction="down", steps=3, *, target=None, dry_run=False)`
  - `drag(start_x, start_y, end_x, end_y, *, duration_seconds=0.3, dry_run=False)`
  - `stop()`: Trigger emergency stop on active input work.
- **`KeyboardToolService`** (`jarvis_lite/tools/keyboard_tools.py`):
  - `press(key, *, target, count=1, dry_run=False)`
  - `repeat(key, count, *, target, dry_run=False)`
  - `shortcut(shortcut_spec, *, target, dry_run=False)`
  - `type_text(text, *, target, dry_run=False)` — UTF-16 LE `KEYEVENTF_UNICODE` batching for English, Hindi, Hinglish, and surrogate pairs.
  - `stop()`

## 3. Verification Levels & Honesty
- `CURSOR_POSITION_VERIFIED`: Read-only `GetCursorPos` or `SetCursorPos` confirmed within +/-2 px.
- `INPUT_SUBMITTED`: Win32 `SendInput` accepted all generated input structs (application-side UI effect is not assumed).
- `PARTIALLY_EXECUTED`: Sequence stopped early due to cancellation, emergency stop, timeout, or focus loss (`side_effect_possible=True`).
- `NOT_EXECUTED`: Dry-run, policy rejection, disabled, or pre-execution cancellation.

## 4. Safety & Privacy Boundaries
- **Verified Foreground Target**: All keyboard/text operations require an explicit verified target (`request.target`) currently in the foreground (re-checked between typing batches and key repeats).
- **Terminal Typing Restriction**: Processes (`cmd.exe`, `powershell.exe`, `pwsh.exe`, `windowsterminal.exe`, `wt.exe`, `conhost.exe`, `mintty.exe`, `bash.exe`) and terminal window classes (`ConsoleWindowClass`, `CASCADIA_HOSTING_WINDOW_CLASS`) are blocked.
- **Protected & Self-Targets**: Elevated/system classes and JARVIS-owned windows are blocked (`TARGET_RESTRICTED`).
- **Named UI Elements**: Clicking by UI element name (e.g. `"click the first youtube video"`) returns `NOT_IMPLEMENTED` (reserved for Phase 03/08).
- **Privacy Filtering**: Typed text (`arguments["text"]`) is never stored in `InputActionResult`, `CommandResult.data`, or log messages (`log_typed_text=false`).
