"""Tests for intelligent recognition uncertainty, intent ambiguity, missing targets, and stale context clarifications."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.voice.interaction.models import VoicePipelineStatus
from jarvis_lite.voice.voice_router import VoiceCommandBridge


class TestVoiceClarification(unittest.TestCase):
    def test_distinguishes_recognition_intent_target_literal_and_stale_context(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            bridge = VoiceCommandBridge(command_service=app.command_service, config=snap.config)

            # 1. Recognition uncertainty on numeric utterance ("Sir, maine 40 suna hai. Kya ye correct hai?")
            rec_unc = bridge.process_raw_transcript_text(
                "Volume chalis kar do.",
                quality_flags=("EXCESSIVE_BACKGROUND_NOISE",),
                reviewed_by_user=False,
            )
            self.assertEqual(rec_unc.status, VoicePipelineStatus.CLARIFICATION_REQUIRED)
            self.assertEqual(rec_unc.error_code, "TRANSCRIPT_RECOGNITION_UNCERTAIN")
            assert rec_unc.clarification is not None
            self.assertEqual(rec_unc.clarification.category, "RECOGNITION_UNCERTAINTY")
            self.assertIn("40", rec_unc.clarification.question)

            # 2. Intent ambiguity when active media player exists ("kam karo" -> system volume vs YouTube volume)
            bridge.session.record_verified_outcome(
                target_type="media_player",
                target_id="yt_page_1",
                display_label="YouTube Video",
                session_id=bridge.session.session_id,
                verified=True,
            )
            amb_kam = bridge.process_raw_transcript_text("Kam karo.")
            self.assertEqual(amb_kam.status, VoicePipelineStatus.CLARIFICATION_REQUIRED)
            assert amb_kam.clarification is not None
            self.assertEqual(amb_kam.clarification.category, "INTENT_AMBIGUITY")

            # 3. Missing target
            miss = bridge.process_raw_transcript_text("Open app.")
            self.assertEqual(miss.status, VoicePipelineStatus.CLARIFICATION_REQUIRED)

            # 4. Literal spelling uncertainty ("C plus plus")
            lit = bridge.process_raw_transcript_text("Search YouTube for C plus plus tutorials.")
            self.assertEqual(lit.status, VoicePipelineStatus.CLARIFICATION_REQUIRED)
            assert lit.clarification is not None
            self.assertEqual(lit.clarification.category, "LITERAL_SPELLING")

            # 5. Stale context expiration
            bridge.session.record_verified_outcome(
                target_type="window",
                target_id="999",
                display_label="Notepad",
                session_id=bridge.session.session_id,
                verified=True,
                ttl_seconds=5.0,
            )
            # Simulate expiry cleanly by marking stale (or negative/expired TTL test in security suite)
            bridge.session.mark_stale("window")
            stale_res = bridge.process_raw_transcript_text("Isko minimize karo.")
            self.assertEqual(stale_res.status, VoicePipelineStatus.CLARIFICATION_REQUIRED)
            self.assertEqual(stale_res.error_code, "VOICE_CONTEXT_STALE")
            assert stale_res.clarification is not None
            self.assertEqual(stale_res.clarification.category, "STALE_CONTEXT")
        finally:
            app.shutdown()


if __name__ == "__main__":
    unittest.main()
