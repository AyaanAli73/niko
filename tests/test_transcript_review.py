"""Tests for user transcript review, raw_text immutability, and proposal invalidation on correction."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.voice.interaction.models import VoicePipelineStatus
from jarvis_lite.voice.voice_router import VoiceCommandBridge


class TestTranscriptReviewAndCorrection(unittest.TestCase):
    def test_correction_preserves_raw_text_and_invalidates_prior_confirmations(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize(
            runtime_overrides={
                "voice": {"routing": {"enabled": True, "execution_mode": "review_and_confirm"}}
            }
        )
        try:
            bridge = VoiceCommandBridge(command_service=app.command_service, config=snap.config)
            first = bridge.process_raw_transcript_text("Open Chrome.")
            self.assertEqual(first.status, VoicePipelineStatus.CONFIRMATION_REQUIRED)
            old_conf_id = first.confirmation_id
            old_prop = first.proposal
            assert first.reviewed_transcript is not None and old_conf_id is not None and old_prop is not None

            # User corrects transcript to Notepad!
            second = bridge.correct_and_reprocess(first.reviewed_transcript, "Open Notepad.")
            self.assertEqual(second.status, VoicePipelineStatus.CONFIRMATION_REQUIRED)
            assert second.reviewed_transcript is not None and second.proposal is not None
            self.assertEqual(second.reviewed_transcript.raw_text, "Open Chrome.")  # raw_text immutable!
            self.assertEqual(second.reviewed_transcript.reviewed_text, "Open Notepad.")
            self.assertEqual(second.reviewed_transcript.revision, 2)
            self.assertTrue(second.reviewed_transcript.invalidated_previous)
            self.assertEqual(second.proposal.arguments, {"alias": "notepad"})
            self.assertNotEqual(second.confirmation_id, old_conf_id)

            # Attempting to execute old confirmation token or stale proposal must fail cleanly!
            stale_exec = bridge.confirm_and_execute(
                first,
                confirmation_id=old_conf_id,
                channel="TRUSTED_UI_BUTTON",
            )
            self.assertEqual(stale_exec.status, VoicePipelineStatus.BLOCKED)
            self.assertFalse(stale_exec.executed)
            self.assertEqual(stale_exec.error_code, "VOICE_PROPOSAL_EXPIRED")
        finally:
            app.shutdown()


if __name__ == "__main__":
    unittest.main()
