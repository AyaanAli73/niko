# Optional Piper Neural TTS Setup & Licensing (Phase 07, Part 7.5)

## Overview
Piper (`piper-tts==1.9.2`) is an **optional, disabled-by-default** CPU neural TTS fallback (`[voice.tts.piper].enabled = false`, `automatic_downloads = false`).

## Compatibility Verification (`Python 3.14.4` x64)
- Dry-run check (`pip install --dry-run --no-cache-dir --only-binary=:all: piper-tts==1.9.2`) resolves cleanly with `piper_tts-1.9.2-cp39-abi3-win_amd64.whl` (~34.8 MB) and existing `onnxruntime==1.32.0` + `numpy==2.5.5` + `pathvalidate==3.3.1`.
- Not installed automatically; requires explicit user approval.

## Candidate Voices (`models/tts/piper/manifest.example.json`)
- Hindi: `hi_IN-rohan-medium` (`22050 Hz`)
- British English: `en_GB-alan-low` (`16000 Hz`)

## Licensing & Safety
- `piper-tts` is licensed under **GPL-3.0-or-later**; per-voice model licenses (`MODEL_CARD` / `LICENSE`) must be reviewed individually before distribution.
- Enforces `use_gpu = false`, `automatic_downloads = false`, `require_asset_verification = true`, and workspace-contained paths.
