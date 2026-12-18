"""End-to-end mocked application, CLI routing, and preview-only non-execution tests for Part 6.3."""

from __future__ import annotations

import dataclasses
import math
import struct
import unittest
from pathlib import Path

from jarvis_lite.brain.models import RoutingDecisionStatus
from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.backend import FakeAudioBackend
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.recognition.provider import FakeSpeechRecognitionProvider
from jarvis_lite.voice.recognition.recognition_service import SpeechRecognitionService


class TestSttIntegration(unittest.TestCase):
    def test_stt_status_and_preview_only_transcribe_never_auto_executes(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        app.initialize()
        try:
            svc = app.command_service

            # Routing works deterministically
            dec = svc.route_only("stt status")
            self.assertEqual(dec.status, RoutingDecisionStatus.MATCHED)
            self.assertEqual(dec.existing_command_id, "voice.stt_status")

            st_res = svc.process_text("stt status")
            self.assertEqual(st_res.status, CommandResultStatus.SUCCESS)
            self.assertEqual(st_res.command_id, "voice.stt_status")
            self.assertTrue(st_res.data["diagnostics"]["preview_only"])

            # Default config has stt.enabled=false
            tr_disabled = svc.process_text("transcribe")
            self.assertEqual(tr_disabled.status, CommandResultStatus.NOT_AVAILABLE)
            self.assertEqual(tr_disabled.error_code, "STT_DISABLED")

            # Wire FakeAudioBackend + FakeSpeechRecognitionProvider with stt & capture enabled
            eff_cfg = dataclasses.replace(
                app.snapshot.config,
                voice=dataclasses.replace(
                    app.snapshot.config.voice,
                    capture=dataclasses.replace(app.snapshot.config.voice.capture, enabled=True),
                    stt=dataclasses.replace(
                        app.snapshot.config.voice.stt,
                        enabled=True,
                        privacy=dataclasses.replace(app.snapshot.config.voice.stt.privacy, allow_temporary_wav=True),
                    ),
                ),
            )
            app._config_manager._snapshot = dataclasses.replace(app.snapshot, config=eff_cfg)

            samples = [int(4000 * math.sin(2.0 * math.pi * 440.0 * i / 16000.0)) for i in range(16000)]
            fake_audio = FakeAudioBackend(
                auto_push_chunks=[(struct.pack("<320h", *samples[i : i + 320]), False) for i in range(0, len(samples), 320)]
            )
            budget = ResourceBudgetManager(eff_cfg.performance, target_dir=Path("."))
            cap_mgr = VoiceCaptureManager(config=eff_cfg, project_root=Path("."), budget_manager=budget, backend=fake_audio)
            stt_prov = FakeSpeechRecognitionProvider(
                config=eff_cfg,
                raw_text="open notepad",
                detected_language="en",
                no_speech_prob=0.05,
                avg_logprob=-0.2,
            )
            stt_svc = SpeechRecognitionService(config=eff_cfg, project_root=Path("."), budget_manager=budget, provider=stt_prov)
            svc._services["voice_capture"] = cap_mgr
            svc._services["speech_recognition"] = stt_svc

            # Capture via test command then transcribe
            cap_res = svc.process_text("test microphone 1")
            self.assertIn(cap_res.status, {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING})

            # Even if transcript says "open notepad", transcribe must be preview-only!
            tr_res = svc.process_text("transcribe")
            self.assertIn(tr_res.status, {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING})
            self.assertEqual(tr_res.data["raw_text"], "open notepad")
            self.assertTrue(tr_res.data["complete"])
            self.assertTrue(tr_res.data["preview_only"])
            self.assertIn("Preview Only", tr_res.message)

            # future.voice.stt continuous voice command mode stays NOT_IMPLEMENTED
            fut = svc.process_text("listen to my voice")
            self.assertEqual(fut.status, CommandResultStatus.NOT_IMPLEMENTED)
        finally:
            app.shutdown()

    def test_doctor_reports_stt_honestly(self) -> None:
        rep = run_health_check()
        comps = {c.identifier: c for c in rep.components}
        self.assertIn("speech_recognition", comps)
        self.assertTrue(comps["speech_recognition"].implemented)
        self.assertIn(comps["speech_recognition"].status, {"DISABLED", "NOT_CONFIGURED", "WARNING", "HEALTHY"})


if __name__ == "__main__":
    unittest.main()
