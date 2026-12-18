# JARVIS Lite — System Controls Architecture

## Layered Flow
```
User Text (EN / HI / Hinglish)
      |
      v
Commands Engine (parser.py + handlers/system_controls.py)
      |
      v
Public Facades (tools/audio.py, tools/display.py, tools/power.py, tools/media.py)
      |
      v
Domain Controllers (tools/system_control/*)
  - Validation (bounds, finite numbers, step clamping)
  - Serialization (threading.Lock around audio read-modify-write)
  - Single-use session confirmations (AudioConfirmationManager, PowerConfirmationManager)
  - Mandatory state read-back & endpoint ID binding
      |
      v
Native Windows Adapters (tools/windows_native/*)
  - audio_backend.py  -> Lazy Pycaw + STA COM apartment lifecycle (eRender only)
  - display_backend.py -> COM WbemScripting WmiMonitorBrightness + dxva2.dll
  - power_api.py       -> ctypes GetSystemPowerStatus + psutil.sensors_battery()
  - media_backend.py   -> WinRT SMTC probe + strictly gated global key fallback
```

## Key Engineering Guarantees
1. **Lazy COM Loading**: `pycaw` and `comtypes` are imported inside `PycawAudioBackend` methods rather than module startup, keeping non-audio CLI latency near zero.
2. **Thread-Safe STA COM Lifecycle**: `_com_apartment()` calls `ole32.CoInitializeEx(None, 2)` and only calls `CoUninitialize()` when returning `S_OK` (`0`) or `S_FALSE` (`1`), preserving unrelated callers on MTA (`RPC_E_CHANGED_MODE`).
3. **Render-Only Device Enumeration**: `EnumAudioEndpoints(EDataFlow.eRender.value, 0x0000000F)` ensures recording/microphone devices are never activated or inspected.
4. **Isolated Confirmation Domains**: Window-close (`ConfirmationManager`), high-volume audio (`AudioConfirmationManager`), and OS power (`PowerConfirmationManager`) confirmations never share tokens across categories, sessions, or expirations.
