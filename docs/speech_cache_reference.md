# Bounded Two-Tier Speech Cache Reference (Phase 07, Part 7.4)

## Eligibility Policy (`jarvis_lite/voice/cache/cache_policy.py`)
Caching is strictly restricted by default:
- `static_phrases_only = true`: Only reviewed, non-personal phrases in `STATIC_PHRASE_ALLOWLIST` (e.g., `"certainly, sir."`, `"understood, sir."`, `"ji sir."`, `"जी सर।"`) are eligible.
- `cache_private_content = false`: Dynamic text, redacted/sensitive responses (`privacy_status != "CLEAR"`), `CONFIRMATION_REQUIRED`, `ERROR`, `PERMISSION_DENIED`, and `windows_sapi` / `text_only` providers bypass the cache.
- Canonical SHA-256 keys (`compute_speech_cache_key`) bind `provider_id`, `model_asset_digest`, `voice_id`, `language`, `normalized_text`, `phoneme_or_tokens`, `vocabulary_revision`, `lexicon_revision`, `speech_speed`, `sample_rate`, `channels`, and `sample_format`.

## Two-Tier Storage (`jarvis_lite/voice/cache/speech_cache.py`)
- **Tier 1 (In-Memory LRU)**: `memory_enabled = true`, `memory_max_entries = 32`, `memory_max_bytes = 4194304` (`4 MiB`). Active entries pinned via `pin()` / `unpin()` are skipped during LRU eviction.
- **Tier 2 (Optional Disk Cache)**: `disk_enabled = false` by default (`disk_directory = "data/voice/cache"`, `disk_max_entries = 64`, `disk_max_bytes = 16777216`). Uses atomic writes with SHA-256 + PCM frame verification, rejects symlinks/reparse points, and `clear_owned_cache()` deletes only `.wav`/`.json` pairs owned by the cache.
- **Startup Prewarm**: `prewarm_on_startup = false` by default (`maximum_prewarm_phrases = 10`); prewarm synthesizes waveforms without audible playback.
