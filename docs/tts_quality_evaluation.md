# TTS Quality Evaluation & Listening Procedure (Phase 07, Part 7.5)

## Corpus Architecture (`tests/fixtures/speech/`)
- `listening_corpus.jsonl`: `60` reviewed cases (`20` English, `20` Hindi Devanagari, `20` Hinglish) split into `tuning` and `eval` sets covering greetings, acknowledgements, verified successes, errors, clarifications, confirmations, numbers, units, and uncertainty.
- `pronunciation_corpus.jsonl`: `27` technical & brand pronunciation cases (`JARVIS`, `Chrome`, `YouTube`, `VS Code`, `Blender`, `Python`, `GitHub`, `Netlify`, `JavaScript`, `React`, `Unity`, `Qwen`, `Whisper`, `Kokoro`, `ONNX`, `GGUF`, `CPU`, `GPU`, `RAM`, `SSD`, `PDF`, `HTML`, `API`, `C++`, `C#`, `SQL`, `JSON`).
- `semantic_integrity_cases.jsonl`: `10` critical contrast cases (negation, numeric preservation, partial vs complete, confirmation vs completion, submitted vs verified).
- `interruption_cases.jsonl`: `6` interruption lifecycle scenarios.

## Human Listening Evaluation (`scripts/tts_listening_test.py`)
- Rating scale (`1–5`): Intelligibility, Naturalness, Pronunciation, Pacing, Clarity.
- Privacy locks: `persist_listening_ratings = false`, `save_generated_test_audio = false`, `require_explicit_playback = true`, `allow_microphone_measurement = false`.
- **Honesty rule**: When `listener_count == 0`, status remains `VERIFICATION_PENDING`; ratings are never fabricated.
