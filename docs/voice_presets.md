# Voice Presets Reference (Phase 07, Part 7.1)

Configured in `config/voice_presets.json` via `VoicePresetRegistry`:

| Preset ID | Provider | Voice ID | Language | Kokoro Code | Status / Notes |
|---|---|---|---|---|---|
| `jarvis_classic` | `kokoro_onnx` | `bm_george` | `en-GB` | `b` | Default British English male candidate (provisional pending listening eval) |
| `jarvis_hindi` | `kokoro_onnx` | `hm_omega` | `hi-IN` | `h` | Default Hindi male candidate (requires Hindi phonemizer verification) |
| `jarvis_us_male` | `kokoro_onnx` | `am_michael` | `en-US` | `a` | Optional US English male candidate |
| `jarvis_en_female` | `kokoro_onnx` | `af_heart` | `en-US` | `a` | Optional US English female candidate |
| `jarvis_hi_female` | `kokoro_onnx` | `hf_alpha` | `hi-IN` | `h` | Optional Hindi female candidate |
| `sapi_en_desktop` | `windows_sapi` | Installed Windows EN desktop voice | `en-US` | — | Verified operational (`Microsoft David Desktop`, `409`); Hindi not supported |

- Presets are immutable JSON specs separated cleanly from executable model paths.
- Voice-language mismatches (e.g., requesting `bm_george` for Devanagari Hindi) raise `TTS_VOICE_MISMATCH`.
