# TTS Troubleshooting Guide (Phase 07, Part 7.1)

- **`TTS_DEPENDENCY_MISSING` (`onnxruntime` / `phonemizer` / `espeakng-loader`)**: Neural TTS dependencies are optional and omitted by default; Windows SAPI English fallback remains operational. Approve and install `requirements/voice-tts.txt` when ready for Kokoro.
- **Why `kokoro-onnx` 0.6.1 is not used**: Upstream `requires-python = ">=3.10,<3.14"` conflicts with Python 3.14.4. Use the built-in direct ONNX adapter instead of `--ignore-requires-python`.
- **`TTS_ASSETS_MISSING`**: Run `.\.venv\Scripts\python.exe -m scripts.prepare_tts_model --plan` and explicitly run `--download --approve-digest` or `--offline-import <dir> --approve-digest`.
- **`TTS_HINDI_SAPI_UNAVAILABLE`**: Windows desktop installations typically omit Hindi SAPI (`439`) tokens; JARVIS Lite refuses to read Devanagari Hindi with an English SAPI voice and preserves text output cleanly.
- **`TTS_UNKNOWN_PHONEME` / `TTS_CONTEXT_LIMIT_EXCEEDED` / `TTS_INPUT_TOO_LONG`**: Silent dropping and truncation are disabled (`max_input_characters = 500`, `max_phoneme_context = 510`).
- **Blocked SSML (`TTS_SYNTHESIS_FAILED`)**: Plain text only is permitted (`allow_ssml_or_xml = false`).
