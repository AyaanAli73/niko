# Speech Interruption & Half-Duplex Coordination (Phase 07, Part 7.4)

## Interruption Mechanisms (`[voice.tts.interruption]`)
- **Typed / Command Stop (`voice.stop_speaking`)**: Cancels active synthesis/playback, clears pending lower/all queued items (`cancel_pending_on_stop = true`), bumps `active_generation`, and discards late native waveforms (`discard_late_synthesis = true`).
- **Push-to-Talk (PTT) Barge-In (`push_to_talk_interrupts_speech = true`)**: `MicrophoneCoordinator.handle_push_to_talk_interrupt()` stops active playback first, verifies playback stop, waits if needed, and starts PTT capture only if the PTT control is still held.
- **Locked Safety Invariants**:
  - `allow_spoken_barge_in = false` (no full-duplex open microphone during assistant speech).
  - `stop_acknowledgement_audio = false` (stopping speech never speaks `"Speech stopped"`).
  - `audio_coordination.mode = "half_duplex"`.

## Interruption Outcomes
- `PLAYBACK_STOPPED`: Audible playback halted cleanly via `SpeakerController.stop_playback()`.
- `SYNTHESIS_CANCELLED`: Pending or in-progress synthesis cancelled before playback.
- `CLEANUP_PENDING` / `CLEANUP_UNVERIFIED` / `FAILED`: Honest status if hardware stop verification cannot complete cleanly.
