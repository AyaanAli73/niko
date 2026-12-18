# Speech Recognition Provider Registry & Fallback Policies (Phase 06, Part 6.5)

## 1. Registered Providers
Managed through `SpeechProviderRegistry` (`jarvis_lite/voice/recognition/provider_registry.py`):
- `whisper_cpp` (Default): Multilingual (`auto`, `en`, `hi`), Hinglish code-switching supported, standalone CPU `whisper-cli.exe` (`MIT`).
- `vosk_hi`: Optional single-language Hindi (`hi`), no Hinglish guarantee (`Apache-2.0`).
- `vosk_en_us`: Optional single-language US English (`en-us`), partial preview isolation (`Apache-2.0`).
- `vosk_en_in`: Optional single-language Indian English (`en-in`), partial preview isolation (`Apache-2.0`).

## 2. Readiness States
Providers honestly report one of: `DISABLED`, `DEPENDENCY_MISSING`, `ASSETS_MISSING`, `INCOMPATIBLE`, `AVAILABLE`, `OPERATIONALLY_VERIFIED`, `RESOURCE_BLOCKED`, or `FAILED`. Importing a module alone never marks a provider verified.

## 3. Selection & Bounded Fallback Invariants
- `[voice.providers].selection_mode = "manual"` and `automatic_fallback = false` by default.
- Switching during an active recognition request is blocked (`STT_CONCURRENT_REQUEST_BLOCKED`).
- Switching requires trusted local user/UI approval (`STT_PROVIDER_SWITCH_DENIED` on autonomous/workflow callers).
- Optional verified fallback (`selection_mode = "verified_fallback"`) triggers strictly at most `1` attempt on technical errors (`STT_TIMEOUT`, `STT_PROCESSING_FAILED`, `STT_RUNTIME_INCOMPATIBLE`, `STT_RESOURCE_BLOCKED`), respects language bounds, never reruns executed actions, and flags conflicting numeric/target outputs (`STT_PROVIDER_CONFLICT`) for user clarification.
- Single-heavy-worker isolation (`_SHARED_HEAVY_COORDINATOR`) prevents running Whisper, multiple Vosk workers, and Qwen simultaneously.
