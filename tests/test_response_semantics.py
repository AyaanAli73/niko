"""Tests for semantic fact preservation, negation, & observed values across personalities."""

from __future__ import annotations

import unittest
from pathlib import Path

from niko.core.application import NikoApplication
from niko.responses import ResponseContext, ResponseService
from niko.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus


class TestResponseSemantics(unittest.TestCase):
    def test_adjusted_volume_uses_observed_value_and_negation_preserved(self) -> None:
        app = NikoApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            svc = ResponseService(config=snap.config, project_root=Path("."))
            adj = ActionResult(
                request_id="v1",
                tool_id="audio.set_volume",
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.ADJUSTED_VALUE_VERIFIED,
                safe_message="Observed volume 38%",
                observed_state={"volume": 38, "requested_volume": 40},
            )
            for pers in ("classic_jarvis", "friendly", "professional", "minimal"):
                msg = svc.render_from_action_result(
                    adj,
                    context=ResponseContext(preferred_language="en", personality_id=pers),
                )
                self.assertIn("38", msg.speech_text)
                self.assertGreaterEqual(len(msg.warnings), 1)

            fail_hi = ActionResult(
                request_id="f1",
                tool_id="apps.open",
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.FAILED,
                safe_message="Chrome open nahi ho paya.",
            )
            for pers in ("classic_jarvis", "friendly", "professional", "minimal"):
                msg = svc.render_from_action_result(
                    fail_hi,
                    context=ResponseContext(preferred_language="hinglish", personality_id=pers),
                )
                self.assertIn("nahi", msg.speech_text.lower())
                self.assertNotIn("khul gaya", msg.speech_text.lower())
        finally:
            app.shutdown()
