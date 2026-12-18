# Offline Speech Recognition Setup Guide (Phase 06, Part 6.3)

JARVIS Lite uses the **multilingual** Whisper Tiny model (`ggml-tiny.bin`, NOT `ggml-tiny.en.bin`) executed strictly on CPU through a standalone verified `whisper.cpp` native runtime (`whisper-cli.exe`, release `b5907`, MIT License).

## 1. Installed & Verified Pinned Assets

- **Manifest**: [`models/stt/manifest.example.json`](../models/stt/manifest.example.json)
- **Local Verification Receipt**: `models/stt/manifest.local.json`
- **Primary Model**: `whisper_tiny_multilingual` (`ggml-tiny.bin`, `77,691,713` bytes, SHA-256 `be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21`, source `ggerganov/whisper.cpp`, License: MIT)
- **Alternative Quantized Model**: `whisper_tiny_q5_1_multilingual` (`ggml-tiny-q5_1.bin`, `32,152,673` bytes, SHA-256 `818710568da3ca15689e31a743197b27ff9576237bda97bd1b469c3d7`)
- **Runtime Binary**: `ggml-org/whisper.cpp` release `b5907` (`whisper-bin-x64.zip`, `9,168,428` bytes, SHA-256 `ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b`, installed under `runtimes/whisper_cpp/whisper-cli.exe` with 15 DLLs, License: MIT)

## 2. Inspect, Verify, or Prepare Assets

Always inspect readiness before authorizing downloads or running transcription:

```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_speech_model --plan --json
.\.venv\Scripts\python.exe -m scripts.prepare_speech_model --verify --json
.\.venv\Scripts\python.exe -m scripts.inspect_stt --json
```

To download explicitly after reviewing storage & digests:

```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_speech_model --download --json
```

To import previously downloaded archives completely offline:

```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_speech_model --offline-import --model-file path\to\ggml-tiny.bin --runtime-zip path\to\whisper-bin-x64.zip --json
```

## 3. Enabling Preview-Only Offline Speech Recognition

By default (`config/config.toml`), `[voice.stt].enabled = false` and `[voice.stt.privacy].allow_temporary_wav = false`. To opt in for explicit Push-to-Talk transcript previews:

1. Ensure `[voice.capture].enabled = true` and `[voice.stt].enabled = true` in `config/config.toml`.
2. Set `[voice.stt.privacy].allow_temporary_wav = true` so the short-lived per-request cleaned WAV in `data/voice/tmp/` may be passed to `whisper-cli.exe`.
3. Keep `preview_only = true` and `automatic_action_execution = false` (enforced by configuration validation).

## 4. Language Policy

`[voice.stt].language` accepts only `auto` (recommended for Hinglish and mixed English/Hindi), `en`, or `hi`. Invented codes such as `hinglish` are rejected (`STT_LANGUAGE_UNSUPPORTED`). Translation (`translate = true`) is locked disabled so spoken commands retain native words verbatim.
