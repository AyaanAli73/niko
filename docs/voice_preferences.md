# Voice Preferences & Speech Speed Reference (Phase 07, Part 7.3)

## 1. Voice Presets (`config/voice_presets.json`)
- Verified Kokoro defaults: `jarvis_classic` (`bm_george`, `en-GB`), `jarvis_hindi` (`hm_omega`, `hi-IN`).
- Optional candidates: `jarvis_us_male` (`am_michael`), `jarvis_en_female` (`af_heart`), `jarvis_hi_female` (`hf_alpha`).
- Offline desktop fallback: `sapi_en_desktop` (`Microsoft David Desktop`, US English only; Hindi SAPI unavailable).

## 2. Speech Speed Controls
- Named presets (`SPEECH_SPEED_PRESETS`): `slow` (`0.85`), `relaxed` (`0.95`), `natural` (`1.00`), `responsive` (`1.10`), `fast` (`1.20`), bounded strictly to `0.5..2.0`.
- Kokoro ONNX consumes the float multiplier directly; Windows SAPI maps via `map_kokoro_speed_to_sapi_rate` (`-10..10` COM `Rate`, non-linear approximation).
- Neither personality changes nor speed commands automatically download voices or mutate system mixer volume (`modify_system_volume = false`).
