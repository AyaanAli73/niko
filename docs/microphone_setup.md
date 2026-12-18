# Microphone Setup Guide (Phase 06, Part 6.1)

JARVIS Lite uses a local, CPU-first microphone input layer built on `sounddevice` (PortAudio) without requiring NumPy, external cloud APIs, or automatic background listening.

## Prerequisites
- Windows 10/11 x64, Python 3.14.4 x64 inside `.venv`.
- `sounddevice>=0.5.6,<0.6.0` (verified wheel: `sounddevice-0.5.6-py3-none-win_amd64.whl` + `cffi-2.1.1`).
- Windows Microphone Privacy Permission enabled for Desktop apps (`Settings -> Privacy & security -> Microphone`).

## 1. Inspect Available Microphones (Read-Only)
Listing microphones never opens or starts any audio capture stream:
```powershell
.\.venv\Scripts\python.exe -m scripts.inspect_microphones --list --formats
```
Use `--include-excluded` to see why playback/loopback devices (such as `Stereo Mix` or `PC Speaker`) are excluded from selectable microphones.

## 2. Enable Opt-In Voice Capture
By default, `[voice.capture].enabled` is `false` in `config/config.toml` for strict privacy:
```toml
[voice.capture]
enabled = true
```
Keep all privacy locks intact (`push_to_talk = true`, `continuous_listening = false`, `allow_background_recording = false`, `start_recording_on_launch = false`, `wake_word_enabled = false`, `save_audio = false`, `log_audio_payload = false`).

## 3. Select & Test a Microphone
Inside the JARVIS shell (`.\.venv\Scripts\python.exe -m jarvis_lite`):
- `list microphones` (or `microphone devices dikhao` / `माइक्रोफोन दिखाओ`)
- `voice status` (or `current microphone batao`)
- `select microphone <index|id|name>` (or `use default microphone`)
- `test microphone` (runs a bounded 2-second test and reports RMS/Peak dBFS)
- `push to talk` (opens the Tkinter Hold-to-Talk panel)

Or via CLI smoke utility:
```powershell
# Safe synthetic verification (no physical mic opened):
.\.venv\Scripts\python.exe -m scripts.microphone_smoke_test --synthetic

# Explicit live physical microphone smoke test (bounded 2s):
.\.venv\Scripts\python.exe -m scripts.microphone_smoke_test --real-device --seconds 2.0
```

## Troubleshooting
- **`VOICE_CAPTURE_DISABLED`**: Set `[voice.capture].enabled = true` in `config/config.toml`.
- **`MICROPHONE_AMBIGUOUS`**: Windows often exposes the same microphone under multiple host APIs (MME, DirectSound, WASAPI, WDM-KS). Specify the exact bracketed index or `mic_<id>` from `inspect_microphones`.
- **`CAPTURE_SILENCE_ONLY` / low dBFS**: Verify your microphone hardware mute switch and Windows Input Volume settings.
- **STT Note**: Offline Speech-to-Text (`whisper.cpp` / Part 6.3) and Voice Activity Detection (Part 6.2) are not implemented yet; `"listen to my voice"` remains `NOT_IMPLEMENTED`.
