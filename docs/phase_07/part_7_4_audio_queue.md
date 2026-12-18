# Phase 07 — Part 7.4: Asynchronous Speech Queue, Caching & Half-Duplex Coordination

## Status
- **Implementation**: Complete (`part_7_5_ready = true`, `phase_07_complete = false` until Part 7.5).
- **Audio & Listening Gate**: `VERIFICATION_PENDING` until live human listening and physical PTT barge-in verification are explicitly confirmed.

## Delivered Modules
- **Config & Locks**: `VoiceTtsQueueConfig`, `VoiceTtsCacheConfig`, `VoiceTtsInterruptionConfig`, `VoiceAudioCoordinationConfig` in `jarvis_lite/config/schema.py`, `defaults.py`, `loader.py`, `validator.py`, `config/config.toml`, `config/config.example.toml`, and `data/voice/cache/` in `.gitignore`.
- **Bounded Speech Cache**: `jarvis_lite/voice/cache/{models.py,cache_policy.py,speech_cache.py}`.
- **Chunking, Coordination & Async Scheduler**: `jarvis_lite/voice/playback/{models.py,sentence_chunker.py,microphone_coordinator.py,speech_scheduler.py}`.
- **Service & Command Integration**: `jarvis_lite/voice/tts.py`, `jarvis_lite/responses/response_service.py`, `jarvis_lite/voice/synthesis/diagnostics.py`, `jarvis_lite/core/health.py`, `jarvis_lite/commands/handlers/voice_commands.py`, `jarvis_lite/brain/intent_catalog.py`, `jarvis_lite/brain/rules/voice.py`.
- **CLI Diagnostics & Gates**: `scripts/{inspect_speech_queue.py,inspect_speech_cache.py,speech_queue_smoke_test.py,speech_interruption_test.py,benchmark_speech_pipeline.py,speech_queue_quality_gate.py}`.
- **Automated Tests**: 10 dedicated test suites (`tests/test_sentence_chunking.py` through `tests/test_speech_shutdown.py`).

## Observed Verification & Benchmark Results
- `speech_queue_quality_gate --full`: `status = VERIFICATION_PENDING` (`part_7_5_ready = true`, `phase_07_complete = false`, `tests_passed = true`, `privacy_locks_ok = true`, `kokoro_neural_ready = true`, `blockers = []`).
- `benchmark_speech_pipeline --real-provider --compare-cache --compare-prefetch`:
  - `chunking_ms = 0.0785 ms` (`4` chunks), `idle_stop_latency_ms = 0.049 ms`, `baseline_rss_mb = 44.04 MB`, `after_rss_mb = 107.89 MB`.
  - `kokoro_onnx` `4`-chunk utterance: `cold_first_audio_ms = 2312.03 ms` (`cold_total_ms = 8214.84 ms`), `warm_first_audio_median_ms = 1293.19 ms` (`warm_total_median_ms = 7360.75 ms`).
  - Static-phrase cache (`"Certainly, sir."`): `miss_ms = 1407.17 ms` -> `hit_ms = 0.32 ms`.
  - Lookahead prefetch (`prefetch_chunks = 1` vs `0`): `7225.67 ms` -> `6750.58 ms`.
- `doctor --json`: `voice_speech_queue` = `HEALTHY`.
