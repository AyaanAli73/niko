# Wake-Word Privacy, False-Wake Prevention & Authorization Boundaries (Phase 06, Part 6.5)

## 1. Push-to-Talk vs Wake Mode Distinction
- **Push-to-Talk (Default)**: The microphone remains closed until the user explicitly holds the Push-to-Talk button/hotkey or triggers a bounded capture command.
- **Wake Mode (Explicit Opt-In Only)**: While `voice.wakeword.enabled = true` and explicitly armed, the selected microphone continuously processes bounded `80 ms` (`1280` samples / `2560` bytes) audio frames in RAM.
- `[voice.wakeword].enable_on_application_startup = false`, `save_ambient_audio = false`, and `log_wake_audio = false` are strictly locked.

## 2. Authorization & Anti-Bypass Rules
1. Wake detection (`Hey Jarvis`) is **NOT** speaker authentication (`speaker_identity_verified = false`) and **NOT** action authorization (`treat_wake_as_auth = false`, `allow_direct_tool_execution = false`).
2. Wake detection can at most transition into bounded pre-rolled command capture (`<= 1.0 s` transient rolling RAM buffer + `<= 15.0 s` command capture), routed strictly through `SpeechRecognitionService` + Part 6.4 `VoiceCommandBridge` (`PREVIEW_ONLY` / `REVIEW_AND_CONFIRM`).
3. Spoken confirmation words (`haan`, `yes`, `kar do`) never bypass `TRUSTED_UI_BUTTON` or `TYPED_CONFIRMATION`.
4. Emergency stop, Windows session lock, or privacy failure suspends wake listening (`SUSPENDED`) and refuses automatic resumption without explicit local user re-enablement.
5. `suspend_wake_listening(reason="assistant_playback")` and `resume_wake_listening()` prepare clean hooks for Phase 07 TTS without claiming unimplemented acoustic echo cancellation (external TV/radio/other speakers can still trigger wake phrases).
