# Voice Command Reference & Review Flow (Phase 06, Part 6.4)

## 1. End-to-End Voice Command Pipeline

1. Explicit Push-to-Talk microphone capture (`VoiceCaptureManager`) + VAD (`VoiceActivityService`) + offline Whisper Tiny (`SpeechRecognitionService`).
2. Recognition quality check (`assess_recognition_for_routing`): rejects cancelled, no-speech, overflowed, or corrupted captures (`VOICE_REQUEST_CANCELLED`, `TRANSCRIPT_EMPTY`, `TRANSCRIPT_INVALID`).
3. Hindi/Hinglish/English normalization (`VoiceTranscriptNormalizer`) preserving `raw_text` and protecting literal payloads.
4. Critical token guard (`audit_critical_tokens`) & contextual reference resolver (`VoiceCommandSession`).
5. Phase 05 `BrainRouter` fast path (plus sequential Qwen fallback only when enabled, unresolved, non-negated, and strictly grounded against transcript slots).
6. Trusted `REVIEW_AND_CONFIRM` UI button or `--confirm` CLI gate (`VOICE_CONFIRMATION_REQUIRED`) -> canonical `ToolExecutor` -> verified `ActionResult`.

## 2. Diagnostic & Testing CLI Commands

- `voice normalizer status` (`voice.normalizer_status`) — inspect normalization policy, scripts, and dictionary sizes.
- `voice routing status` (`voice.routing_status`) — inspect `execution_mode`, review locks, and `stt_assets_verified`.
- Developer CLIs:
  - `.\.venv\Scripts\python.exe -m scripts.inspect_voice_normalizer --json`
  - `.\.venv\Scripts\python.exe -m scripts.inspect_voice_routing --json`
  - `.\.venv\Scripts\python.exe -m scripts.normalize_transcript --text "वॉल्यूम चालीस कर दो।" --mode bilingual`
  - `.\.venv\Scripts\python.exe -m scripts.voice_command_smoke_test --text "Open Notepad" --json`

## 3. Execution Policies

- **`preview_only` (default)**: Transcribes, normalizes, and previews proposals with zero desktop mutations.
- **`review_and_confirm`**: Issues single-use confirmations bound to session, transcript revision, tool ID, argument hash, target, and expiry (`60s`).
- **`approved_low_risk`**: Locked and rejected during Part 6.4 until Part 6.5 completion.
