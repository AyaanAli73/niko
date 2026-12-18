"""Tests for privacy redaction, traceback stripping, & inert untrusted values."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.responses import ResponseContext, ResponseService
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus


class TestResponsePrivacy(unittest.TestCase):
    def test_credentials_paths_and_ssml_sanitized_in_speech(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            svc = ResponseService(config=snap.config, project_root=Path("."))
            ctx = ResponseContext(preferred_language="en", personality_id="classic_jarvis")
            ar = ActionResult(
                request_id="priv1",
                tool_id="files.read_text",
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.FAILED,
                safe_message=r"Failed at C:\Users\Owner\secret.txt with password=Alpha911 and <speak>boom</speak>",
            )
            msg = svc.render_from_action_result(ar, context=ctx)
            self.assertNotIn("Alpha911", msg.speech_text)
            self.assertNotIn(r"C:\Users\Owner", msg.speech_text)
            self.assertNotIn("<speak>", msg.speech_text)
            self.assertIn("redacted sensitive value", msg.speech_text)
        finally:
            app.shutdown()
