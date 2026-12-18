# Phase 02, Part 2.4 — Windows System Controls

- **Task ID**: JARVIS-P02-004
- **Status**: Implemented & Verified (Core Audio, Battery, Brightness WMI/DXVA2, Restricted Power Policy, Optional Media Stub)
- **Python Runtime**: Python 3.14.4 x64 (`.venv`) + `pycaw 20260927` + `comtypes 1.5.0` (`+3.03 MiB` in `.venv\Lib\site-packages`).

## Implemented Components
- **Audio (`jarvis_lite/tools/audio.py`, `system_control/audio_controller.py`, `windows_native/audio_backend.py`)**:
  - Default multimedia playback endpoint volume retrieval, bounded set/increase/decrease, mute/unmute, read-only playback device listing (`eRender` only), endpoint ID binding across write + mandatory read-back, serialization lock, high-volume single-use confirmation (`> 80%`).
- **Brightness (`jarvis_lite/tools/display.py`, `system_control/brightness_controller.py`, `windows_native/display_backend.py`)**:
  - Pure COM `WmiMonitorBrightness` + `dxva2.dll` physical monitor brightness inspection and bounded write (`min_brightness_percent = 10`, disabled by default until enabled).
- **Battery & Power Diagnostics (`jarvis_lite/tools/power.py`, `system_control/battery_service.py`, `windows_native/power_api.py`)**:
  - `psutil.sensors_battery()` + `GetSystemPowerStatus` combining AC/battery source, charging bit check (`0x08`), runtime sentinels (`-1`, `-2`, `0xFFFFFFFF`), and desktop no-battery safety.
- **Media (`jarvis_lite/tools/media.py`, `system_control/media_controller.py`, `windows_native/media_backend.py`)**:
  - Disabled by default (`[media].enabled = false`); detects absence of optional WinRT SMTC bindings honestly without faking app-level media control.
- **Restricted Power (`jarvis_lite/tools/system_control/power_policy.py`, `power_controller.py`)**:
  - All disruptive actions (`shutdown`, `restart`, `sleep`, `hibernate`, `lock`, `sign_out`) disabled by default; `--force` blocked; dry-run evaluated safely; OS execution remains disabled in Part 2.4.
- **CLI, Config & Health**: `[audio]`, `[display]`, `[battery]`, `[media]`, `[power]` schema & validator checks; 27 Part 2.4 commands + EN/HI/Hinglish parser rules; `doctor` Part 2.4 checks; `scripts/inspect_system_controls.py` & opt-in `scripts/system_controls_smoke_test.py`.
