# Phase 02, Part 2.3 — Keyboard and Mouse Control

- **Task ID**: JARVIS-P02-003
- **Status**: Implemented & Verifying
- **Scope**: Native Windows Win32 keyboard, mouse, multilingual text typing, target/terminal guards, input cleanup, and temporary emergency stop.

## Implemented Components
- `jarvis_lite/tools/windows_native/input_api.py` & `hotkey_api.py`: Win32 `SendInput` (40-byte x64 `INPUT`), `GetCursorPos`, `SetCursorPos`, `GetAsyncKeyState`, `WindowFromPoint`, `ClientToScreen`, `RegisterHotKey` loop.
- `jarvis_lite/tools/input_control/`: `errors.py`, `models.py`, `coordinates.py`, `input_state.py`, `shortcuts.py`, `unicode_input.py`, `target_guard.py`, `emergency_stop.py`, `mouse.py`, `keyboard.py`, `executor.py`, `factory.py`.
- `jarvis_lite/tools/mouse_tools.py` & `keyboard_tools.py`: Public `MouseToolService` & `KeyboardToolService` facades.
- `jarvis_lite/commands/handlers/input_controls.py` + `parser.py` + `handlers/__init__.py`: 12 new commands (`mouse.*`, `keyboard.*`, `automation.stop`) with English/Hindi/Hinglish routing and Part 2.4 (`future.system.volume`) placeholder update.
- `jarvis_lite/config/`: `InputControlConfig` schema, defaults, loader, and `SECURITY_POLICY_VIOLATION` validation.
- `jarvis_lite/core/health.py`: Reports `Keyboard & Mouse Control (Part 2.3)` health status.
- `scripts/inspect_input.py` & `scripts/input_smoke_test.py`: Read-only diagnostic CLI and opt-in isolated Tkinter smoke script.

## Intentionally Deferred
- Clicking named UI/browser items by text label -> Phase 03/08.
- System volume, brightness, power controls -> Part 2.4.
- Unified AI Tool Registry (`ToolResult` adapters) -> Part 2.5.
