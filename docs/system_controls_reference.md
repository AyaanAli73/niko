# JARVIS Lite — System Controls Reference (Phase 02, Part 2.4)

## 1. Overview
Part 2.4 implements bounded, offline, read-back-verified Windows audio endpoint controls via `pycaw` (`20260927`) and `comtypes` (`1.5.0`), read-only battery/power diagnostics via `psutil` and Win32 `GetSystemPowerStatus`, hardware-dependent display brightness (`WMI` / `DXVA2`), optional media transport controls (disabled by default), and default-disabled restricted power policies.

## 2. Public Facades (`jarvis_lite/tools/`)
- **`AudioToolService`** (`jarvis_lite/tools/audio.py`):
  - `get_volume()` / `set_volume(percent)` / `increase_volume(percent=None)` / `decrease_volume(percent=None)`
  - `get_mute_state()` / `mute()` / `unmute()`
  - `list_devices()` / `get_default_device()`
- **`DisplayToolService`** (`jarvis_lite/tools/display.py`):
  - `list_displays()`, `get_brightness()`, `set_brightness()`, `increase_brightness()`, `decrease_brightness()`
- **`BatteryService` / `PowerToolService`** (`jarvis_lite/tools/power.py`):
  - `battery_status()`, `power_status()`, and confirmation/policy-gated power operations (`lock`, `sleep`, `hibernate`, `shutdown`, `restart`, `sign_out` — disabled by default).
- **`MediaToolService`** (`jarvis_lite/tools/media.py`):
  - `status()`, `play()`, `pause()`, `next()`, `previous()` (disabled by default).

## 3. Verification States
- **`STATE_READBACK_VERIFIED`** (`SUCCESS_VERIFIED`): Read-back getter matches the requested value within exact precision (`<= 0.1%`) or exact mute boolean.
- **`ADJUSTED_STATE_VERIFIED`** (`ADJUSTED_VALUE_VERIFIED`): Hardware step quantization occurred within narrow tolerance (`+/-1%` audio, `+/-2%` display).
- **`UNVERIFIED`** (`ACTION_REQUESTED_UNVERIFIED`): Write succeeded or was submitted, but getter failed or read-back differed beyond tolerance.
- **`NOT_EXECUTED`**: Validation failure, dry-run, disabled feature, cancellation, or confirmation gate prevented OS mutation.

## 4. Safety Policies
- High-volume transitions (`> 80%` threshold) and high-volume unmute require single-use session confirmation when `high_volume_confirmation_enabled = true`.
- Ordinary volume adjustment preserves current mute state (`unmute_on_volume_change = false`) and setting volume to `0%` does not implicitly mute.
- Brightness minimum visibility floor defaults to `10%` (`min_brightness_percent = 10`); black overlay hacks are never used.
- Power transitions (`shutdown`, `restart`, `sleep`, `hibernate`, `lock`, `sign_out`) stay disabled by default and block all `--force` flags.
