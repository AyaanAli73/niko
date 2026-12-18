# Phase 06, Part 6.3 — Whisper Tiny Multilingual & whisper.cpp Integration Report

## Implemented Components
- **Package**: `jarvis_lite/voice/recognition/` (`15` modules) + facade [`jarvis_lite/voice/stt.py`](../../jarvis_lite/voice/stt.py)
- **Configuration**: `[voice.stt]`, `[voice.stt.privacy]`, and `[voice.stt.quality]` in `config/config.toml` & `config/config.example.toml` (`schema.py`, `defaults.py`, `loader.py`, `validator.py`)
- **UI & Commands**: Extended `VoiceCapturePanel` (`jarvis_lite/interface/voice_capture_panel.py`) with language selector, verbatim raw transcript preview, isolated user-correction input, retry, discard, and cancel controls; registered `voice.stt_status` and preview-only `voice.transcribe`; integrated read-only `doctor` `speech_recognition` check and `JarvisApplication.shutdown()` teardown.
- **CLIs & Fixtures**: `scripts/prepare_speech_model.py`, `scripts/inspect_stt.py`, `scripts/stt_smoke_test.py`, `scripts/benchmark_stt.py`, `scripts/stt_quality_gate.py`, and bilingual evaluation fixtures (`tests/fixtures/transcripts/corpus.jsonl`).

## Verified Results on Windows 11 x64 (Python 3.14.4, 2 Threads CPU)
- **Asset Verification**: Streaming SHA-256 & GGML verified `models/stt/ggml-tiny.bin` (`77,691,713` bytes, `be07e048...`) and `runtimes/whisper_cpp/whisper-cli.exe` (`b5907`, 15 DLLs, `models/stt/manifest.local.json`).
- **Offline Mocked Suite**: `29 passed` across 10 STT test modules (`tests/test_stt_*.py`, `test_whisper_runtime.py`, `test_transcript_*.py`) plus `5 passed` in `test_voice_integration.py` & `test_vad_integration.py`; `ruff check --ignore E501` clean.
- **Real `whisper-cli.exe` + `ggml-tiny.bin` Observations**:
  - `1.2s` synthetic 440 Hz tone -> `EMPTY_TRANSCRIPT` (`1419.08 ms` total, `1269.73 ms` inference, `186.46 MB` peak RSS, `cleanup_status=cleaned`).
  - `1.775s` offline Windows SAPI `en-US` WAV (`"open notepad"`, `lang=auto`) -> `raw_text="Open Notepad."` (`detected_language="en"`, `1468.82 ms` total, `1320.24 ms` inference, `RTF=0.8275`, `187.16 MB` peak RSS, `cleanup_status=cleaned`).
  - `3.02s` offline Windows SAPI `en-US` WAV (`"search youtube for python tutorial"`): `-l en` -> `raw_text="Search YouTube for Python Tutorial"` (`912.63 ms` total, `763.11 ms` inference, `RTF=0.3022`, `188.18 MB` peak RSS); `-l auto` -> `1369.57 ms` total (`RTF=0.4535`, `187.14 MB` peak RSS, `0` residual temp files).
- **Honest Verification Boundaries**: Physical live microphone Hindi/Hinglish human-voice accuracy and Qwen+Whisper alternating runtime stress were not executed as live human audio in this run (`future.voice.stt` continuous spoken command loop remains `NOT_IMPLEMENTED` pending Part 6.4+ Hinglish normalization & confirmation integration).
