# Asynchronous Speech Queue Architecture (Phase 07, Part 7.4)

## Overview
Part 7.4 upgrades JARVIS Lite's single-utterance TTS pipeline (`jarvis_lite/voice/tts.py`) with a bounded, priority-aware, single-synthesis / single-playback asynchronous scheduler (`jarvis_lite/voice/playback/speech_scheduler.py`).

## Pipeline Stages
1. **Sentence & Clause Chunking (`sentence_chunker.py`)**:
   - Splits English, Hindi (`।`, `॥`), and Hinglish text at safe sentence boundaries (`preferred_chunk_characters = 160`, `maximum_chunk_characters = 300`, `maximum_chunks_per_job = 8`).
   - Preserves decimals (`1.5`, `3.14.4`), honorifics (`Dr.`, `Mr.`), IP addresses (`192.168.1.1`), filenames (`Report.txt`), currencies (`₹25.50`), URLs (`example.com`), and negation words (`not`, `नहीं`, `mat`, `nahi`).
   - Falls back to clause boundaries only when a sentence exceeds `maximum_chunk_characters`.
2. **Priority Scheduling & Backpressure (`speech_scheduler.py`)**:
   - `SpeechPriority` ordering: `CRITICAL_NOTICE (0)` > `CONFIRMATION (1)` > `CLARIFICATION (2)` > `FINAL_RESULT (3)` > `CONVERSATIONAL_REPLY (4)` > `ACKNOWLEDGEMENT (5)` > `OPTIONAL_PROGRESS (6)`.
   - Bounded queues: `maximum_pending_jobs = 4`, `maximum_ready_chunks = 2`, `maximum_ready_audio_bytes = 4194304` (`4 MiB`), `maximum_concurrent_synthesis = 1`, `maximum_concurrent_playback = 1`.
   - Lookahead prefetch (`prefetch_chunks = 1`) prepares the next chunk while the current chunk plays.
3. **Stale Speech Prevention**:
   - Rejects jobs before cache lookup, synthesis, or playback if `expires_at` has passed, `request_generation != active_generation`, cancellation is triggered, or `configuration_fingerprint` changed.
4. **Half-Duplex Coordination (`microphone_coordinator.py`)**:
   - Suspends wake-word listening once before chunk 0, keeps microphone closed across all chunks of a job, and waits `post_playback_cooldown_ms = 300` before restoring previously armed wake listening (never auto-resuming after emergency stop or user disablement).
