# Voice Execution Security Boundaries (Phase 06, Part 6.4)

1. **No Raw Whisper Auto-Execution**: Whisper transcripts enter solely as data in `CommandRequest(input_source=InputSource.VOICE)`.
2. **Spoken Confirmation Words Blocked**: Bare utterances like `"Haan"`, `"Yes"`, `"Kar do"`, `"हाँ"` yield `VOICE_CONFIRMATION_UNTRUSTED` (`allow_voice_confirmation_for_mutations = false`) and can only execute via trusted UI buttons (`TRUSTED_UI_BUTTON`) or explicit typed CLI flags (`TRUSTED_TYPED_CONFIRM`).
3. **Correction Invalidates Obsolete State**: Editing a transcript in `VoiceCapturePanel` or `TranscriptReviewCoordinator` keeps `raw_text` immutable, bumps `revision`, bumps `request_generation`, and immediately invalidates all pending `VoiceConfirmationRecord` tokens (`VOICE_PROPOSAL_EXPIRED`).
4. **Qwen Fallback Containment**: When Qwen runs sequentially after Whisper exits, `_validate_qwen_against_grounded_transcript` rejects any proposal that alters grounded numbers, app aliases, search queries, typing strings, or negated utterances.
5. **Contextual Isolation & Unverified Results**: `VoiceCommandSession` tracks only positively verified targets within the active `session_id` with bounded TTL (`VOICE_CONTEXT_STALE` across sessions or expiry). Unverified `ActionResult`s never enter context.
6. **Privacy & Destructive Blocks**: `save_transcripts = false`, `log_raw_transcripts = false`, `allow_external_translation = false`, `allow_fuzzy_execution = false`, and `allow_destructive_voice_execution = false`.
