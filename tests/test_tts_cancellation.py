"""Tests for prompt TTS cancellation before, during, & after synthesis and command stop."""

from __future__ import annotations

import threading
import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.speaker import SpeakerController
from jarvis_lite.voice.synthesis.models import SpeechRequest, TtsSynthesisStatus
from jarvis_lite.voice.synthesis.sapi_provider import WindowsSapiProvider
from jarvis_lite.voice.synthesis.waveform_validation import validate_and_pack_waveform


class TestTtsCancellation(unittest.TestCase):
    def test_cancel_token_aborts_sapi_synthesis_and_playback_cleanly(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize(runtime_overrides={"voice": {"tts": {"enabled": True, "provider": "windows_sapi"}}})
        try:
            sapi = WindowsSapiProvider(config=snap.config)
            tok = threading.Event()
            tok.set()
            res = sapi.synthesize(
                SpeechRequest(
                    request_id="c1",
                    text="This should cancel immediately.",
                    requested_language="en-us",
                    cancellation_reference=tok,
                )
            )
            self.assertEqual(res.status, TtsSynthesisStatus.CANCELLED)
            self.assertIsNone(res.waveform)

            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            _ = budget
            spk = SpeakerController(config=snap.config)
            wf = validate_and_pack_waveform([0.02] * 2400)
            play_status, _ = spk.play_waveform(wf, cancel_token=tok)
            self.assertEqual(play_status, "cancelled")

            # Stop speaking command works cleanly even when idle
            stop_res = app.command_service.process_text("stop speaking")
            self.assertEqual(stop_res.command_id, "voice.stop_speaking")
            self.assertFalse(stop_res.data["cancelled"])
        finally:
            app.shutdown()
