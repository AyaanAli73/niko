# Whisper Tiny & whisper.cpp Troubleshooting Guide

## 1. `STT_TEMP_WAV_NOT_ALLOWED`
- **Cause**: `whisper-cli.exe` reads WAV audio files, and `[voice.stt.privacy].allow_temporary_wav` defaults to `false`.
- **Resolution**: Set `[voice.stt.privacy].allow_temporary_wav = true` in `config/config.toml` (or pass `--allow-temp-wav` in `scripts/stt_smoke_test.py`). Each per-request WAV and JSON under `data/voice/tmp/` is deleted in `finally` immediately after parsing.

## 2. `STT_ASSETS_MISSING` or `STT_MODEL_HASH_MISMATCH`
- **Cause**: `models/stt/ggml-tiny.bin`, `runtimes/whisper_cpp/whisper-cli.exe`, or one of the 15 runtime DLLs is missing or altered.
- **Resolution**: Run `.\.venv\Scripts\python.exe -m scripts.prepare_speech_model --verify --json`. Re-download with `--download` or re-import with `--offline-import`.

## 3. `STT_RESOURCE_BLOCKED` or `STT_CONCURRENT_REQUEST_BLOCKED`
- **Cause**: Either Qwen is actively generating (`ModelLifecycleState.GENERATING`), another STT request is running (`maximum_concurrent_requests = 1`), or available RAM is below budget thresholds.
- **Resolution**: Wait for active Qwen or Whisper inference to finish and retry cleanly. Idle Qwen instances are automatically unloaded before Whisper starts.

## 4. `TRANSCRIBED_REVIEW_REQUIRED` on Clear Audio
- **Cause**: In `whisper.cpp` `b5907`, standard `-oj` JSON omits `no_speech_prob` and `avg_logprob`. Because `confidence_available = false`, Part 6.3 raises `CONFIDENCE_METADATA_UNAVAILABLE` and marks `review_required = true` rather than fabricating confidence values.

## 5. `EMPTY_TRANSCRIPT` or `NO_SPEECH` on Synthetic Sine Wave or Silence
- **Cause**: Non-speech tones or quiet room audio legitimately produce empty text or `[BLANK_AUDIO]` / `[SILENCE]` markers.
- **Resolution**: Use real spoken speech (live Push-to-Talk microphone or spoken WAV fixture) rather than pure tone test signals when testing recognition accuracy.
