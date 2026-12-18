# Speech Recognition Architecture (Phase 06, Part 6.3)

## Overview

Part 6.3 adds offline speech-to-text on top of Part 6.1 (canonical `16 kHz / mono / int16` PCM capture) and Part 6.2 (adaptive VAD segmentation) without spawning persistent audio/AI daemons or executing recognized speech automatically.

## Module Layout (`jarvis_lite/voice/recognition/` & `jarvis_lite/voice/stt.py`)

- `models.py` / `errors.py`: Typed contracts (`RecognitionRequest`, `TranscriptResult`, `TranscriptSegment`, `RecognitionMetrics`, `TranscriptStatus`, `SttLifecycleState`, `SttLocalReceipt`) and `21` typed `STT_*` error codes. `.to_safe_dict(include_transcript_text=False)` redacts spoken text by default.
- `manifest.py` / `asset_manager.py`: Loads `models/stt/manifest.example.json`, blocks English-only `.en.` models (`STT_MODEL_FORMAT_INVALID`), enforces approved HTTPS origins on explicit downloads, performs streaming SHA-256 + GGML magic verification, and persists DLL/executable digests in `models/stt/manifest.local.json`.
- `audio_preparation.py` / `language_policy.py`: Enforces canonical `16000 Hz / 1 ch / int16` PCM, duration limits (`0.1s..30s`), overflow/incomplete capture rejection, VAD `no_speech` suppression, and strict `{auto, en, hi}` validation.
- `temporary_workspace.py`: Creates isolated `data/voice/tmp/stt_<uuid>/` workspaces only when `allow_temporary_wav = true`, writing `input.wav` exclusively with `O_CREAT | O_EXCL` via stdlib `wave` and reporting `cleanup_status` + `temp_files_remaining` in `finally`.
- `whisper_cli.py` / `process_manager.py`: Builds `shell=False` CPU invocations (`-m`, `-f`, `-t`, `-l`, `-ng`, `-oj`, `-of`, minimal `PATH` env, blocking `whisper-stream.exe`/`whisper-command.exe`) inside a `WindowsJobObject` (`ActiveProcessLimit = 1`, `2 GiB` memory limit, `KILL_ON_JOB_CLOSE`) with daemon stream drainers, monotonic deadlines, cooperative cancellation, and peak RSS/CPU sampling.
- `resource_policy.py`: Coordinates `_SHARED_HEAVY_COORDINATOR` with `LocalModelService` (Qwen) so only one heavy local inference worker runs at a time, cleanly unloading idle Qwen weights when needed without interrupting active LLM generation (`ModelLifecycleState.GENERATING`).
- `transcript_parser.py` / `transcript_quality.py`: Reads `whisper-cli.exe` JSON with strict UTF-8 decoding, symlink/escape/freshness checks, capture-relative offset calculation, verbatim `raw_text` retention, silence/repetition hallucination flags (`EMPTY_TRANSCRIPT`, `SILENCE_MARKER_GENERATED`, `REPEATED_PHRASE_LOOP`), and conservative `review_required = true` escalation when confidence metadata or VAD boundaries are uncertain.
- `provider.py` / `recognition_service.py` / `diagnostics.py`: Implements `DisabledSpeechProvider`, `FakeSpeechRecognitionProvider`, `WhisperCppProvider`, single-flight `SpeechRecognitionService`, and read-only `collect_stt_diagnostics`.

## Safety & Execution Boundary

- Recognized speech stops strictly at preview (`TRANSCRIBED` / `TRANSCRIBED_REVIEW_REQUIRED`) in the CLI (`voice.transcribe`) and Tkinter `VoiceCapturePanel`.
- Hinglish normalization and confirmed spoken action dispatch are deferred cleanly to Part 6.4+.
