# Phase 07, Part 7.1 — Offline Neural TTS & Windows SAPI Fallback Report

- **Status**: `READY` (`tts_quality_gate --full` passed `28/28` checks with user-installed Python 3.14 neural TTS packages & verified Kokoro-82M quantized assets; human listening check can now run live via `--play`).
- **Verified Compatible Approach on Python 3.14.4**:
  - Direct CPU ONNX Runtime adapter (`DirectKokoroOnnxSession` + `KokoroOnnxProvider`) avoids `kokoro-onnx 0.6.1` `<3.14` conflict and supports HuggingFace `onnx-community/Kokoro-82M-v1.0-ONNX` `tokenizer.json` (`model.vocab`, `115` tokens) alongside `config.json`.
  - Live Kokoro CPU synthesis & benchmark (`benchmark_tts --iterations 3`): `kokoro_disk_bytes = 93,414,124`, `kokoro_cpu_en` (`cold_ms = 1831.63`, `warm_median_ms = 1321.47`, `audio_duration_ms = 3500.0`, `mean_rtf = 0.3782`), `baseline_rss = 42.82 MB`, `post_benchmark_rss = 125.88 MB`; Hindi `hm_omega` `"नमस्ते सर। मैं आपकी मदद के लिए तैयार हूँ।"` synthesized `4125.0 ms` (`24000 Hz`, `2234.52 ms` CPU); English `bm_george` `"Good morning, sir."` synthesized `2050.0 ms` (`24000 Hz`, `1580.17 ms` CPU).
  - Genuine Windows SAPI English fallback verified offline (`Microsoft David Desktop - English (United States)`, `22050 Hz` mono `SpMemoryStream`, `median = 49.76 ms`, `mean_rtf = 0.0125`).
  - Missing Windows Hindi SAPI voice handled honestly (`TTS_HINDI_SAPI_UNAVAILABLE` -> `text_only`, zero English-over-Hindi impersonation).
- **Automated Verification**: `tts_quality_gate --full --save-report --json` -> `READY` (`28/28` tests across Part 7.1 + `test_config_validation`, `ruff check --ignore E501` `0` errors, `check_config --validate` `VALID`).
- **Next**: Phase 07, Part 7.2 — Hindi & English TTS Text Normalization, Number Expansion, Brand Pronunciation & Hinglish Code-Switching.
