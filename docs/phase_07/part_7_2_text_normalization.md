# Phase 07, Part 7.2 — Multilingual TTS Text Normalization, Brands, Numbers & Code-Switching Report

- **Status**: Objective Implementation & Evaluation Complete (`part_7_3_ready = true`, `phase_07_complete = false`; human ear listening quality evaluation tracked separately via `--human-listening-verified`).
- **Architecture Delivered**:
  - `jarvis_lite/voice/normalizer.py` facade + 11 cohesive modules under `jarvis_lite/voice/text_normalization/` integrated into `SpeechSynthesisService` (`jarvis_lite/voice/tts.py`), `DualFrontendPhonemizer`, `collect_tts_diagnostics`, and `doctor` (`voice_tts_normalization`).
  - Versioned dictionaries under `config/pronunciation/{brands,technical_terms,roman_hindi,user_overrides.example}.json`.
  - Configuration sections `[voice.tts.normalization]`, `[voice.tts.code_switching]`, `[voice.tts.pronunciation]`.
  - 7 developer/evaluation scripts (`normalize_speech_text.py`, `inspect_pronunciation.py`, `inspect_phonemes.py`, `tts_pronunciation_test.py`, `evaluate_tts_normalization.py`, `benchmark_tts_normalizer.py`, `tts_normalization_quality_gate.py`).
- **Observed Benchmarks & Corpus Results**:
  - Normalization corpus (`tests/fixtures/speech/{normalization,pronunciation,code_switching}_cases.jsonl`): `249 / 249 (100.0%)` passed (`0` failures; semantic negation, quantities, & secret redaction preserved).
  - Normalizer CPU benchmark (`200` iterations): `init = 24.66 ms`, `warm_median = 0.2297 ms`, `warm_p95 = 0.3914 ms` (well below `20.0 ms` target), `rss_delta = +11.89 MB`.
  - Live Kokoro synthesis (`--synthesize-only`):
    - Hindi `hm_omega` (`"Volume 40% hai."` -> `"वॉल्यूम चालीस प्रतिशत है."`): `2925.0 ms` audio (`24000 Hz`, `33` tokens, `espeakng:hi`).
    - English `bm_george` (`"Python 3.14.4 uses 8 GB RAM."` -> `"Python three point fourteen point four uses eight gigabytes ram."`): `5300.0 ms` audio (`24000 Hz`, `72` tokens, `espeakng:en-gb`).
    - Segmented code-switching (`"Google Chrome is ready. अब आप सर्च कर सकते हैं।"`): `2` segments (`bm_george` + `120 ms` pause + `hm_omega`), `5420.0 ms` stitched audio (`57` tokens).
- **Next**: Phase 07, Part 7.3 — JARVIS Voice Personality, Natural Response Templates & Voice Presets.
