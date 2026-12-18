# Phase 06, Part 6.1 — Offline Voice Input & Microphone Capture Foundation

- **Prompt ID**: `JARVIS-P06-001`
- **Status**: `COMPLETED` (`20/20` quality gate checks `PASS`, real Windows PortAudio smoke test verified)
- **Scope Boundary**: Microphone discovery, device selection, format negotiation, push-to-talk bounded PCM capture, pure-Python anti-aliased normalization (`16 kHz / mono / int16`), signal metrics, emergency cancellation, privacy locks, optional diagnostic WAV export, Tkinter Hold-to-Talk panel, CLI scripts, and `doctor` integration.
- **Explicitly Deferred (Not Implemented in Part 6.1)**:
  - Part 6.2: Voice Activity Detection (VAD) and automatic utterance segmentation.
  - Part 6.3+: Offline Speech-to-Text (`whisper.cpp` / `Vosk`). `future.voice.stt` (`"listen to my voice"`) and `doctor`'s `speech_recognition` remain honestly reported as `NOT_IMPLEMENTED`.

## Implemented Components
- **Package**: `jarvis_lite/voice/` (`errors.py`, `models.py`, `backend.py`, `sounddevice_backend.py`, `devices.py`, `device_selection.py`, `audio_format.py`, `audio_buffer.py`, `resampler.py`, `signal_metrics.py`, `permissions.py`, `lifecycle.py`, `capture_session.py`, `recording_indicator.py`, `capture.py`, `push_to_talk.py`, `wav_export.py`, `diagnostics.py`, `__init__.py`).
- **Configuration**: `[voice.capture]` (`VoiceCaptureConfig`) and `[voice.capture.diagnostics]` (`VoiceCaptureDiagnosticsConfig`) validated in `jarvis_lite/config/validator.py`.
- **UI & Commands**: `jarvis_lite/interface/voice_capture_panel.py`, `jarvis_lite/commands/handlers/voice_commands.py`, `jarvis_lite/brain/rules/voice.py`, intents in `jarvis_lite/brain/intent_catalog.py`, shutdown hook in `jarvis_lite/core/application.py`, and read-only health check in `jarvis_lite/core/health.py`.
- **CLIs & Fixtures**: `scripts/inspect_microphones.py`, `scripts/microphone_smoke_test.py`, `scripts/benchmark_audio_capture.py`, `scripts/voice_capture_quality_gate.py`, and `tests/fixtures/audio/fixture_builder.py`.

## Observed Hardware & Benchmark Results (Windows 11 x64, Python 3.14.4)
- **Live PortAudio Host Enumeration (`inspect_microphones.py --list --include-excluded`)**:
  - Backend: `sounddevice==0.5.6` (`cffi==2.1.1`, `pycparser==3.12`, PortAudio V19.7.0, zero NumPy).
  - `7` selectable microphone endpoints across MME / DirectSound / WASAPI / WDM-KS (default: `[1] [MME] Microphone Array (Realtek(R) Au`).
  - `2` loopback/playback endpoints automatically excluded (`[13] PC Speaker (Realtek HD Audio output with SST)` and `[16] Stereo Mix (Realtek HD Audio Stereo input)`).
- **Live Real-Device Bounded Capture (`benchmark_audio_capture.py --real-device --seconds 3.0`)**:
  - Discovery time: `750.01 ms`, baseline RSS `29.34 MB` -> peak RSS `45.89 MB` (`rss_delta_mb = +0.66 MB` during capture).
  - Pure-Python DSP (3.0s stereo -> `16 kHz` mono `int16`): `48 kHz -> 16 kHz` in `964.05 ms`, `44.1 kHz -> 16 kHz` in `189.37 ms`, metrics `6.7 ms`, buffer lifecycle `0.46 ms`.
  - Anti-aliasing filter verified (`18 kHz` @ `48 kHz -> 16 kHz` attenuated to `-65.11 dBFS`).
  - Real mic stream: `2.96 s` captured cleanly (`process_cpu_percent = 0.3%`, `rms_dbfs = -30.58`, `peak_dbfs = -14.02`, `overflowed = false`), zero files written to disk.
- **Quality Gate (`voice_capture_quality_gate.py --full --real-device`)**: `PASS (20/20 PASS, 0 FAIL, 0 PENDING)`.
