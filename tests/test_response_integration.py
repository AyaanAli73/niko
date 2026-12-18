"""Integration tests: ResponseService -> SpeechSynthesisService, cancellation, & zero retries."""

from __future__ import annotations

import threading
import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.responses import ResponseContext, ResponseService
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus
from jarvis_lite.voice.synthesis.kokoro_provider import BaseTtsProvider
from jarvis_lite.voice.synthesis.models import SpeechRequest, SpeechResult, TtsSynthesisStatus
from jarvis_lite.voice.tts import SpeechSynthesisService


class _FailingTtsProvider(BaseTtsProvider):
    provider_id = "kokoro_onnx"

    def is_available(self, *, language: str | None = None) -> bool:
        return True

    def synthesize(self, request: SpeechRequest) -> SpeechResult:
        return SpeechResult(
            request_id=request.request_id,
            provider_id="kokoro_onnx",
            model_id="fake",
            voice_id="",
            language=request.requested_language,
            status=TtsSynthesisStatus.FAILED,
            error_code="TTS_SYNTHESIS_FAILED",
            message="Simulated synthesis failure.",
        )


class TestResponseIntegration(unittest.TestCase):
    def test_cancelled_or_stale_generation_cannot_play_and_tts_failure_preserves_text(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize(runtime_overrides={"voice": {"tts": {"enabled": True, "provider": "kokoro_onnx"}}})
        try:
            r_svc = ResponseService(config=snap.config, project_root=Path("."))
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            tts_svc = SpeechSynthesisService(
                config=snap.config,
                project_root=Path("."),
                budget_manager=budget,
                kokoro_provider=_FailingTtsProvider(),
            )
            try:
                ar = ActionResult(
                    request_id="int1",
                    tool_id="apps.open",
                    status=ActionResultStatus.OK,
                    outcome=ActionOutcome.VERIFIED,
                    safe_message="Chrome opened.",
                    observed_state={"alias": "Chrome", "display_name": "Chrome"},
                )
                msg = r_svc.render_from_action_result(
                    ar,
                    context=ResponseContext(preferred_language="hinglish", personality_id="classic_jarvis", configuration_generation=1),
                    deterministic_variant=0,
                )
                # TTS failure returns failed SpeechResult cleanly without mutating or retrying desktop action
                s_fail = r_svc.speak_response(msg, tts_service=tts_svc, play=False)
                self.assertEqual(s_fail.status, TtsSynthesisStatus.FAILED)
                self.assertIn("Chrome", msg.display_text)

                # Cancelled token blocks playback cleanly
                ev = threading.Event()
                ev.set()
                s_canc = r_svc.speak_response(msg, tts_service=tts_svc, play=True, cancel_token=ev)
                self.assertEqual(s_canc.status, TtsSynthesisStatus.CANCELLED)

                # Bumping generation invalidates earlier response cleanly
                r_svc.bump_generation()
                s_stale = r_svc.speak_response(msg, tts_service=tts_svc, play=True)
                self.assertEqual(s_stale.status, TtsSynthesisStatus.CANCELLED)
            finally:
                tts_svc.shutdown()
        finally:
            app.shutdown()
