# Audio Capture Architecture (Phase 06, Part 6.1)

## Design Overview
All offline microphone capture functionality resides in `jarvis_lite/voice/` and operates strictly on demand under explicit user trigger (push-to-talk or explicit test/record commands).

## Module Breakdown
- `errors.py`: Canonical typed exception (`VoiceCaptureError`) and 23 standardized `VOICE_*` / `CAPTURE_*` / `WAV_*` error codes.
- `models.py`: Immutable contracts (`AudioFormat`, `TARGET_CAPTURE_FORMAT = 16 kHz / mono / int16`, `AudioDeviceInfo`, `DeviceSelectionResult`, `AudioSignalMetrics`, `CaptureRequest`, `CaptureSessionInfo`, `CaptureResult`, `RecordingIndicatorSnapshot`, `CaptureLifecycleState`).
- `backend.py` & `sounddevice_backend.py`: `AudioBackend` interface separating `SoundDeviceAudioBackend` (`sounddevice.RawInputStream` reading CFFI raw buffers directly to `bytes` without NumPy) from `FakeAudioBackend` (test/synthetic use only; never selected as a production fallback).
- `devices.py` & `device_selection.py`: Read-only enumeration filtering out output-only endpoints and loopback/virtual sources (`Stereo Mix`, `PC Speaker`, `What U Hear`, `Loopback`), SHA-256 hardware fingerprinting (`mic_<hex>`), duplicate host-API disambiguation, ambiguity rejection (`MICROPHONE_AMBIGUOUS`), and pre-stream identity revalidation (`MICROPHONE_DISCONNECTED` without silent device switching).
- `audio_format.py`: Hardware stream negotiation preferring `16000 Hz / mono / int16` and falling back cleanly to supported rates (`48000`, `44100`, `32000`, etc.) and stereo when required.
- `audio_buffer.py`: Thread-safe `BoundedAudioBuffer` with fixed byte capacity, frame-aligned overflow counting, post-seal write lock, and explicit zero-fill `discard()`.
- `resampler.py`: Pure Python stdlib (`array('h')`, `math`) stereo-to-mono downmix and 256-phase windowed-sinc anti-aliased downsampler normalizing native audio into `16000 Hz / 1 ch / int16` without NumPy or removed Python 3.14 `audioop`.
- `signal_metrics.py`: Finite PCM RMS, Peak, dBFS (floored at `-96.0 dBFS`, zero `NaN`/`Inf`), silence classification, and clipping counts.
- `capture.py`, `capture_session.py`, `lifecycle.py`, `push_to_talk.py`: Single-session lock, validated state machine (`DISABLED -> IDLE -> STARTING -> RECORDING -> STOPPING -> FINALIZING -> READY/CANCELLED/FAILED -> DISCARDED -> CLOSED`), monotonic max-duration timer, cooperative `cancel_token` support, `PushToTalkController` key-repeat debounce & focus-loss stop, and clean `JarvisApplication.shutdown()` teardown.
- `wav_export.py`: Exclusive no-overwrite (`O_CREAT | O_EXCL`) WAV writer confined to `data/voice/recordings/`, gated by `allow_explicit_wav_export` + `explicit_request=True`.
- `interface/voice_capture_panel.py`: Optional lightweight Tkinter Hold-to-Talk panel with Space/mouse hold, `<FocusOut>` safety stop, and 120 ms level-meter polling.

## Audio Boundary Isolation
Audio stays strictly local inside RAM during Part 6.1 and is discarded on cancellation, discard command, or shutdown. Captured audio bytes are never logged, sent to `BrainRouter`/`Qwen2.5`, played to speakers, or persisted unless explicit opt-in diagnostic WAV export is authorized.
