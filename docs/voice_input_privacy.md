# Voice Input Privacy & Security Model (Phase 06, Part 6.1)

## Non-Negotiable Privacy Guarantees
1. **Explicit Opt-In Required**: `[voice.capture].enabled = false` by default (`VOICE_CAPTURE_DISABLED`). Discovery commands (`list microphones`, `voice status`, `doctor`) never open or start an audio stream.
2. **Zero Background or Idle Listening**:
   - `push_to_talk = true` (mandatory)
   - `continuous_listening = false` (locked in `validator.py`)
   - `allow_background_recording = false` (locked in `validator.py`)
   - `start_recording_on_launch = false` (locked in `validator.py`)
   - `wake_word_enabled = false` (locked in `validator.py`)
   - Attempting to override any of these flags triggers `SECURITY_POLICY_VIOLATION` during configuration validation and `MICROPHONE_PERMISSION_DENIED` at runtime.
3. **Zero Silent Audio Persistence or Payload Logging**:
   - `save_audio = false` and `log_audio_payload = false` are locked `false`.
   - `CaptureResult.to_safe_dict()` explicitly omits raw PCM bytes.
   - `data/voice/recordings/` and `data/voice/*.wav` are ignored in `.gitignore`.
4. **No Autonomous AI or Workflow Activation**: `VoiceCapturePermissionService` permits microphone activation ONLY from interactive user sources (`CLI_INTERACTIVE`, `CLI_ONESHOT`, `DESKTOP_GUI`, `VOICE`, `TRUSTED_APPLICATION_SERVICE`, `INTERNAL_TEST`) and blocks `LOCAL_AI` and `WORKFLOW`.
5. **Loopback & Output Capture Exclusion**: `devices.py` excludes playback capture endpoints (`Stereo Mix`, `PC Speaker`, `What U Hear`, output-only endpoints) so desktop audio is never captured silently as microphone input.
6. **Hardware Identity Lock**: `revalidate_selected_device()` prevents silent fallback to a different microphone if a user-selected device disappears.
7. **Collision-Safe Diagnostic WAV Export**: Requires both `[voice.capture.diagnostics].allow_explicit_wav_export = true` AND explicit `--export-wav` (`explicit_request=True`), enforces containment inside `data/voice/recordings/` without symlinks/traversal, forbids overwriting via `O_CREAT | O_EXCL`, and blocks exporting cancelled, failed, or discarded sessions.
8. **Zero External Audio Transmission**: No audio is transmitted to cloud services or external endpoints.
9. **VAD & Segmentation Privacy (Part 6.2)**:
   - `[voice.vad].save_audio = false` and `log_audio_payload = false` are locked `false`.
   - `UtteranceResult.to_safe_dict()` omits raw PCM bytes; quiet-room calibration retains only statistical `NoiseEstimate` metadata (`noise_floor_dbfs`, `sample_frame_count`) and discards audio immediately.
   - Pre-roll (`PreRollRingBuffer`) only buffers authorized frames inside an active push-to-talk/capture session and never runs while idle.
   - VAD cannot authorize microphone activation, invoke `ToolExecutor`, or execute desktop actions from detected activity.

10. **Transcript Normalization & Voice Routing Privacy (Part 6.4)**:
    - `[voice.normalization].allow_external_translation = false`, `[voice.routing].save_transcripts = false`, and `log_raw_transcripts = false` are locked `false`.
    - `raw_text` remains strictly in memory for the active `TranscriptReviewSession` and is cleared when discarded, superseded, or shut down; safe telemetry logs only hashed/redacted lengths and intent summaries.
    - Voice execution defaults to `execution_mode = "preview_only"` and only permits `review_and_confirm` with `allow_automatic_execution = false`, `allow_voice_confirmation_for_mutations = false`, and `allow_destructive_voice_execution = false`.
    - Spoken confirmation words (`haan`, `yes`, `confirm`) never bypass `TRUSTED_UI_BUTTON` or `TYPED_CONFIRMATION` for state-changing or filesystem-mutating actions.
