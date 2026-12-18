# JARVIS Lite — Input Automation Architecture

## Layered Design
```
CLI / Voice / Future Planner
          |
          v
jarvis_lite/commands/handlers/input_controls.py   (shared Context services)
          |
          +--> MouseToolService (mouse_tools.py) ----+
          |                                          |
          +--> KeyboardToolService (keyboard_tools.py)
                                                     |
                                                     v
                                      InputExecutor (executor.py)
                                   [threading.Lock(blocking=False)]
                                   [Policy checks + Hotkey arming]
                                   [try/finally InputStateTracker.cleanup()]
                                           /                \
                                          v                  v
                              MouseController         KeyboardController
                                    \                      /
                                     v                    v
                     InputTargetGuard  MonitorDiscovery  EmergencyStopController
                                              |
                                              v
                     jarvis_lite/tools/windows_native/input_api.py
                     jarvis_lite/tools/windows_native/hotkey_api.py
```

## Key Technical Decisions
1. **Pure-Win32 `ctypes` (`input_api.py`, `hotkey_api.py`)**: Zero third-party automation packages (no PyAutoGUI, pynput, keyboard, or mouse), eliminating Python 3.14 compatibility risk and avoiding background global hooks.
2. **UTF-16 LE Surrogate-Safe Typing (`unicode_input.py`)**: Text is encoded to UTF-16 LE unsigned 16-bit code units (`struct.unpack`) and submitted via `KEYEVENTF_UNICODE` in 16-unit batches, supporting Devanagari (Hindi), ASCII/English, Hinglish, and non-BMP emojis without layout dependency.
3. **Owned-Input LIFO Cleanup (`input_state.py`)**: `InputStateTracker` records only virtual keys and mouse buttons pressed by JARVIS, releasing them in reverse order inside `InputExecutor`'s `finally` block so user-held physical keys are never disturbed.
4. **Cross-Layer Serialization**: `MouseToolService` and `KeyboardToolService` share a single `InputExecutor` lock in `CommandContext.services["input_executor"]`.
