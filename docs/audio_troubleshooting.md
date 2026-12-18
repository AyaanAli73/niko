# JARVIS Lite — Audio & System Controls Troubleshooting

## 1. Pycaw Import or Dependency Errors
- Verify dependencies inside the project virtual environment:
  ```powershell
  .\.venv\Scripts\python.exe -m pip check
  .\.venv\Scripts\python.exe -m scripts.verify_environment --development
  ```
- Confirm `pycaw` and `comtypes` are installed (`pip install --no-cache-dir -r requirements\base.txt`).

## 2. COM Initialization Failures (`COM_ERROR`)
- Ensure `AudioController` is invoked on Windows with Audio Service (`Audiosrv`) running.
- Cross-thread COM interface pointers are never cached; each backend call initializes its own thread-scoped STA COM apartment cleanly.

## 3. No Playback Endpoint (`NO_PLAYBACK_DEVICE` / `ENDPOINT_DISCONNECTED`)
- Connect or enable a speaker/headphone device in Windows Sound Settings.
- Use `.\.venv\Scripts\python.exe -m scripts.inspect_system_controls --audio-devices` to inspect `ACTIVE`, `DISABLED`, `DISCONNECTED`, and `NOT_PRESENT` playback devices.

## 4. Bluetooth or HDMI Device Switches Mid-Operation (`ENDPOINT_CHANGED`)
- `AudioController` binds each operation to the resolved `endpoint_reference` ID. If the Windows default playback device changes before write or read-back, JARVIS halts safely instead of writing to an unintended device. Retry the command once the preferred output is active.

## 5. Volume Read-Back Mismatch (`ADJUSTED_VALUE_VERIFIED` vs `ACTION_REQUESTED_UNVERIFIED`)
- Some hardware audio drivers quantize discrete volume steps (commonly +/-1%). Differences within `[audio].verification_tolerance_percent` (default `1%`) are reported honestly as `ADJUSTED_VALUE_VERIFIED`; larger mismatches are flagged `UNVERIFIED`.

## 6. Unsupported External Monitor Brightness (`UNSUPPORTED_BRIGHTNESS`)
- Desktop monitors connected via DisplayPort/HDMI often disable DDC/CI or lack WMI brightness drivers. JARVIS honestly reports unsupported displays without using fake black overlays or unverified gamma hacks.
