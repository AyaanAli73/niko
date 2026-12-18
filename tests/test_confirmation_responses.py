"""Tests for exact pending confirmation formatting & expired confirmation rejection."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.responses import ResponseContext, ResponseKind, ResponseService


class TestConfirmationResponses(unittest.TestCase):
    def test_pending_and_expired_confirmations(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            svc = ResponseService(config=snap.config, project_root=Path("."))
            ctx = ResponseContext(preferred_language="hinglish", personality_id="classic_jarvis")

            class _ActivePending:
                confirmation_prompt = "Report.txt ko Final Report.txt rename kar doon?"
                expires_at = "2099-01-01T00:00:00+00:00"

            ok_msg = svc.render_confirmation(_ActivePending(), context=ctx)
            self.assertEqual(ok_msg.response_kind, ResponseKind.CONFIRMATION_REQUIRED)
            self.assertTrue(ok_msg.requires_confirmation)
            self.assertTrue(ok_msg.speech_eligible)
            self.assertIn("Report.txt", ok_msg.display_text)
            self.assertIn("Final Report.txt", ok_msg.display_text)

            class _ExpiredPending:
                confirmation_prompt = "Report.txt ko Final Report.txt rename kar doon?"
                expires_at = "2020-01-01T00:00:00+00:00"

            exp_msg = svc.render_confirmation(_ExpiredPending(), context=ctx)
            self.assertEqual(exp_msg.response_kind, ResponseKind.ERROR)
            self.assertFalse(exp_msg.requires_confirmation)
            self.assertFalse(exp_msg.speech_eligible)
        finally:
            app.shutdown()
