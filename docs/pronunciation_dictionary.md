# Pronunciation Dictionary & Lexicon Policy (Phase 07, Part 7.2)

## 1. Versioned JSON Lexicons (`config/pronunciation/`)
- `brands.json`: Speech-only entries aligned with `ApplicationRegistry` canonical app names & developer tools (`Google Chrome`/`Chrome`, `VS Code`/`Visual Studio Code`, `YouTube`, `Microsoft Edge`, `Notepad`, `Blender`, `Python`, `Qwen`, `Whisper`, `Kokoro`, `JARVIS`).
- `technical_terms.json`: Token-bounded & exact-symbol entries (`C++`, `C#`, `.NET`, `CPU`, `GPU`, `RAM`, `SSD`, `HDD`, `USB`, `PDF`, `HTML`, `CSS`, `API`, `URL`, `UI`, `AI`, `SQL`, `JSON`, `ONNX`, `GGUF`).
- `user_overrides.example.json`: Optional user override schema (`user_overrides_enabled = false` by default; external documents, web pages, transcripts, or Qwen output never write dictionaries).

## 2. Boundary & Safety Enforcement
- `RAM` (`case_sensitive = true`, `whole_token`) maps to `"ram"` / `"रैम"`, while personal name `"Ram"` remains untouched.
- Exact symbols (`C++`, `C#`, `.NET`) match cleanly even before sentence periods (`(?![A-Za-z0-9_+#])(?!\.\w)`).
- Validation rejects control characters, `<speak>` / XML SSML markup, oversized entries (`>80`/`>120` chars), and invalid languages/match modes before compilation (`fail_on_invalid_overrides=True`).
