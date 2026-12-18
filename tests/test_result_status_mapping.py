"""Tests for evidence-based ActionResult -> ResponseKind & verified fact mapping."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.responses import ResponseContext, ResponseKind, ResponseService
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    CleanupState,
)


class TestResultStatusMapping(unittest.TestCase):
    def test_all_core_outcomes_preserve_honest_presentation(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            svc = ResponseService(config=snap.config, project_root=Path("."))
            ctx = ResponseContext(preferred_language="en", personality_id="classic_jarvis")

            dry = svc.render_from_action_result(
                ActionResult(request_id="d1", tool_id="files.create_file", status=ActionResultStatus.OK, outcome=ActionOutcome.DRY_RUN_COMPLETED, safe_message="files.create_file dry run"),
                context=ctx,
            )
            self.assertEqual(dry.response_kind, ResponseKind.INFORMATION)
            self.assertIn("Preview only", dry.speech_text)

            sub = svc.render_from_action_result(
                ActionResult(request_id="s1", tool_id="text.type", status=ActionResultStatus.OK, outcome=ActionOutcome.INPUT_SUBMITTED, safe_message="Submitted 8 chars"),
                context=ctx,
            )
            self.assertEqual(sub.response_kind, ResponseKind.REQUEST_SUBMITTED)

            unv = svc.render_from_action_result(
                ActionResult(request_id="u1", tool_id="browser.play_result", status=ActionResultStatus.OK, outcome=ActionOutcome.UNVERIFIED, error_code="VIDEO_PAGE_OPENED_PLAYBACK_PENDING", safe_message="Opened video page"),
                context=ctx,
            )
            self.assertEqual(unv.response_kind, ResponseKind.UNVERIFIED_RESULT)
            self.assertIn("not be verified", unv.speech_text)

            part = svc.render_from_action_result(
                ActionResult(request_id="p1", tool_id="workflows.run", status=ActionResultStatus.OK, outcome=ActionOutcome.PARTIALLY_EXECUTED, safe_message="3 of 5 done", observed_state={"completed_count": 3, "total_count": 5}),
                context=ctx,
            )
            self.assertEqual(part.response_kind, ResponseKind.PARTIAL_SUCCESS)
            self.assertIn("3", part.speech_text)
            self.assertIn("5", part.speech_text)

            to = svc.render_from_action_result(
                ActionResult(request_id="t1", tool_id="audio.set_volume", status=ActionResultStatus.FAILED, outcome=ActionOutcome.TIMEOUT, error_code="TIMEOUT", safe_message="Timed out"),
                context=ctx,
            )
            self.assertEqual(to.response_kind, ResponseKind.ERROR)
            self.assertIn("timed out", to.speech_text.lower())

            canc = svc.render_from_action_result(
                ActionResult(request_id="c1", tool_id="workflows.run", status=ActionResultStatus.CANCELLED, outcome=ActionOutcome.CANCELLED, cleanup_status=CleanupState.CLEANUP_FAILED, safe_message="Stopped mid-run"),
                context=ctx,
            )
            self.assertEqual(canc.response_kind, ResponseKind.CANCELLED)
            self.assertIn("cleanup uncertain", canc.speech_text.lower())
        finally:
            app.shutdown()
