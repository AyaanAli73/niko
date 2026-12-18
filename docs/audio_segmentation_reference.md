# Audio Segmentation & Utterance Output Reference (Phase 06, Part 6.2)

## Utterance Lifecycle & Boundaries
- **State Machine**: `IDLE -> WAITING_FOR_ACTIVITY -> POSSIBLE_ONSET -> ACTIVE -> POSSIBLE_ENDPOINT -> FINALIZING -> COMPLETED | NO_ACTIVITY | UNCERTAIN | CANCELLED | FAILED`.
- **Onset Confirmation & Immediate Startup Speech**: Requires `onset_confirmation_ms = 60 ms` (3 consecutive active frames) to reject 1-frame transient clicks, while anchoring `speech_start_sample` back to the **candidate** start sample — never discarding early words or requiring initial silence.
- **Pre-Roll Protection (`pre_roll_ms = 300 ms`)**: Retains `4800` samples (`9600` bytes) immediately preceding `speech_start_sample` from the active session's captured PCM buffer (zero recording prior to user authorization).
- **Internal Pause Preservation (`preserve_internal_pauses = true`)**: Brief hesitations (`< trailing_silence_ms = 800 ms`) inside a single command return `POSSIBLE_ENDPOINT -> ACTIVE` continuously without splitting or concatenating frames.
- **Post-Roll Tail Protection (`post_roll_ms = 200 ms`)**: Preserves up to `3200` existing trailing samples after `speech_end_sample` without keeping the microphone open past push-to-talk release or hard duration limits (`15s` default / `30s` max).

## Modes of Operation
- **Mode A (Default): Push-to-Talk with Post-Capture Segmentation**: Mic records strictly while held/triggered; on release/stop, canonical audio is normalized and segmented cleanly (`StopReason.PTT_RELEASED`). Supports all microphone native sample rates (including `44.1 kHz` and `48 kHz`).
- **Mode B (`auto_endpoint_enabled = true`): Push-to-Talk with Live Silence Endpointing**: Uses `LiveVadMonitor` with a bounded non-blocking `queue.Queue` outside the PortAudio callback. Automatically requires direct canonical `16000 Hz / mono / int16` streaming; devices requiring batch resampling report `VAD_LIVE_MODE_UNAVAILABLE` and fall back cleanly to Mode A. Key release always stops capture immediately, and auto-endpointing never restarts capture without a new user press.

## `UtteranceResult` & Quality Flags
Metadata (`to_safe_dict()`) separates metrics, sample boundaries (`segment_start_sample..segment_end_sample`), `stop_reason`, `quality_flags` (`NO_ACTIVITY_DETECTED`, `EXCESSIVE_BACKGROUND_NOISE`, `UTTERANCE_POSSIBLY_TRUNCATED`, `CLIPPING_DETECTED`, etc.), `usable_for_transcription`, and `review_required` from raw `pcm_bytes`. Cancelled or materially overflowed captures return `usable_for_transcription = false` and `pcm_bytes = b""`.
