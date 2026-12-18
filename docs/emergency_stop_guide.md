# JARVIS Lite — Emergency Stop & Safety Recovery Guide

## 1. Emergency Stop Mechanisms
1. **Temporary Global Hotkey (`RegisterHotKey`)**:
   - Armed *only* for the duration of an active non-dry-run desktop input operation and immediately unregistered in `finally`.
   - Supported allowlisted hotkeys (`ALLOWED_HOTKEYS`): `ctrl+alt+f12` (default), `ctrl+alt+pause`, `ctrl+shift+f12`.
   - Pressing the hotkey triggers `EmergencyStopController.trigger_stop()`, setting the shared `threading.Event` cancellation token.
2. **Mouse Corner Fail-Safe**:
   - Controlled by `[input_control].mouse_corner_failsafe_enabled = true`.
   - Coordinates in the primary monitor top-left corner (`x < left + 4 and y < top + 4`) are rejected before execution (`FAILSAFE_CORNER_TARGET`).
   - Moving the physical cursor into that corner during active mouse movement, clicks, or typing trips cancellation on the next step/batch check.
3. **Command Stop**:
   - Typing `stop automation`, `emergency stop`, or `ruko` calls `InputExecutor.stop_active()`.

## 2. Cleanup & Recovery Behavior
- When cancelled or stopped mid-operation, `InputStateTracker.cleanup()` releases any JARVIS-owned mouse button or modifier key in LIFO order.
- If a release fails (`CleanupStatus.CLEANUP_FAILED`), `InputExecutor` sets `_cleanup_blocked = True` and refuses subsequent input actions until manual application recovery (`CLEANUP_BLOCKED`).
