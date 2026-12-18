# Offline TTS Architecture, Normalization, Personality & Async Playback (Phase 07, Parts 7.1–7.4)

## 1. End-to-End Presentation-to-Playback Pipeline
`Trusted CommandResult/ActionResult -> ResponseService -> ResponseMessage -> AsyncSpeechScheduler (Priority Queue & Sentence Chunking) -> SpeechCacheManager (Static-Phrase LRU) / SpeechNormalizer (Part 7.2) -> DirectKokoroOnnxSession / WindowsSapiProvider -> MicrophoneCoordinator (Half-Duplex) -> SpeakerController -> SpeechPlaybackResult`

## 2. Personality & Evidence Separation (Part 7.3)
- `jarvis_lite/responses/` and `jarvis_lite/voice/personality.py` remain strictly presentation-only: they never execute desktop tools, grant permissions, approve confirmations, or retry failed actions if TTS fails.
- Configuration generation tracking (`configuration_generation`) and cancellation tokens reject obsolete pending speech before playback.

## 2. Text Normalization & Strategy Policy (Part 7.2)
- Exposed via `jarvis_lite/voice/normalizer.py` (`SpeechNormalizer`, `SpeechNormalizationResult`, `SpeechPlan`, `SpeechSegment`).
- Supports `hindi_dominant`, `english_dominant`, `mixed_phonemes` (gated/disabled by default), and `segmented` strategies cleanly bounded by `[voice.tts.normalization]` (`max_input_characters = 500`, `max_expanded_characters = 2000`, `max_segments = 8`).
- Preserves original/display text immutably, never translates via cloud services or Qwen, redacts secrets in speech (`preserve_sensitive_values = false`), and validates negation & critical numbers before synthesis.

## 2. Provider Hierarchy & Fallback Policy
- **`kokoro_onnx`**: Direct CPU ONNX adapter (`onnx/model_quantized.onnx`).
- **`windows_sapi`**: Lightweight offline fallback via installed `comtypes` `SAPI.SpVoice` synthesizing plain text (`_SVSF_IS_NOT_XML`) into `SAPI.SpMemoryStream` (`22050 Hz / 1 ch / int16`). Refuses to impersonate Hindi using English desktop SAPI voices (`TTS_HINDI_SAPI_UNAVAILABLE`).
- **`text_only`**: Retains verified plain-text response whenever audio providers or Hindi voices are unavailable, without retrying previously executed desktop actions.

## 3. Resource & Microphone Coordination
- Heavy workloads coordinate mutually exclusively via `_SHARED_HEAVY_COORDINATOR` (`acquire_tts_worker_resources` unloads idle Qwen under single-heavy-worker budget before admitting Kokoro).
- `SpeakerController` refuses to play over active microphone capture (`suspend_recognition = true`), suspends any armed `WakeActivationController` (`reason = "assistant_playback"`), and applies `post_playback_cooldown_ms = 300` before resuming wake listening (never auto-resuming after emergency stop or privacy locks).
- Prompt cancellation covers model loading, phonemization, inference, SAPI speaking, and `sounddevice` 100 ms stream chunks (`stop speaking`).
