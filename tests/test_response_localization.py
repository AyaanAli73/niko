"""Tests for EN/HI/Hinglish localization, explicit fallback, & grounded local-time greetings."""

from __future__ import annotations

import unittest
from datetime import datetime
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.responses import ResponseContext, ResponseKind, ResponseService
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus


class TestResponseLocalization(unittest.TestCase):
    def test_en_hi_hinglish_open_and_time_greetings(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            svc = ResponseService(config=snap.config, project_root=Path("."))
            ar = ActionResult(
                request_id="loc1",
                tool_id="apps.open",
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.VERIFIED,
                safe_message="Google Chrome opened",
                observed_state={"alias": "Chrome", "display_name": "Google Chrome"},
            )
            en_m = svc.render_from_action_result(ar, context=ResponseContext(preferred_language="en", personality_id="classic_jarvis"), deterministic_variant=0)
            hi_m = svc.render_from_action_result(ar, context=ResponseContext(preferred_language="hi", personality_id="classic_jarvis"), deterministic_variant=0)
            hg_m = svc.render_from_action_result(ar, context=ResponseContext(preferred_language="hinglish", personality_id="classic_jarvis"), deterministic_variant=0)
            self.assertIn("Google Chrome", en_m.display_text)
            self.assertIn("खुल गया है", hi_m.display_text)
            self.assertIn("khul gaya hai", hg_m.display_text)

            morning = svc.render_greeting(
                context=ResponseContext(preferred_language="en", personality_id="classic_jarvis"),
                now_local=datetime(2026, 12, 15, 9, 0),
            )
            self.assertEqual(morning.response_kind, ResponseKind.GREETING)
            self.assertIn("Good morning", morning.display_text)
        finally:
            app.shutdown()
