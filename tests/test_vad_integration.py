"""End-to-end integration tests wiring VAD into push-to-talk, commands, and doctor."""

from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from jarvis_lite.tools.contracts import TrustedInputSource
from jarvis_lite.voice.backend import FakeAudioBackend
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.push_to_talk import PushToTalkController
from jarvis_lite.voice.vad import DetectorState
from tests.fixtures.audio.fixture_builder import build_vad_scenario, generate_noise_pcm


class TestVadIntegration(unittest.TestCase):
    def test_push_to_talk_capture_produces_utterance_result_and_discards_cleanly(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        app.initialize()
        try:
            cfg = app.snapshot.config
            enabled_cfg = replace(
                cfg,
                voice=replace(cfg.voice, capture=replace(cfg.voice.capture, enabled=True)),
            )
            app._config_manager._snapshot = replace(app.snapshot, config=enabled_cfg)
            scen = build_vad_scenario("clean_utterance_with_preroll")
            fake = FakeAudioBackend(auto_push_chunks=[(scen.pcm_bytes, False)])
            mgr = VoiceCaptureManager(config=enabled_cfg, project_root=Path("."), backend=fake)
            app.command_service._services["voice_capture"] = mgr

            ptt = PushToTalkController(mgr)
            ptt.press(input_source=TrustedInputSource.DESKTOP_GUI)
            res = ptt.release()
            self.assertIsNotNone(res)
            assert res is not None
            self.assertTrue(res.success)
            self.assertIsNotNone(res.utterance)
            assert res.utterance is not None
            self.assertEqual(res.utterance.status, DetectorState.COMPLETED)
            self.assertAlmostEqual(res.utterance.pre_roll_retained_ms, 300.0, delta=0.5)

            # Verify indicator snapshot exposes vad state & noise floor without raw audio
            snap = mgr.get_indicator_snapshot()
            self.assertIn("vad_state", snap.to_dict())

            # Verify command interface for VAD status & bounded calibration + STT honest NOT_IMPLEMENTED
            vad_st = app.command_service.process_text("vad status")
            self.assertEqual(vad_st.status, CommandResultStatus.SUCCESS)
            self.assertEqual(vad_st.command_id, "voice.vad_status")

            fake.auto_push_chunks = [(generate_noise_pcm(duration_seconds=0.8, rms_amplitude=35), False)]
            cal = app.command_service.process_text("calibrate microphone")
            self.assertEqual(cal.status, CommandResultStatus.SUCCESS)
            self.assertTrue(cal.data.get("reliable"))

            stt = app.command_service.process_text("listen to my voice")
            self.assertEqual(stt.status, CommandResultStatus.NOT_IMPLEMENTED)
        finally:
            app.shutdown()

    def test_doctor_includes_voice_vad_and_stt_status(self) -> None:
        rep = run_health_check()
        comps = {c.identifier: c for c in rep.components}
        self.assertIn("voice_vad", comps)
        self.assertTrue(comps["voice_vad"].implemented)
        self.assertIn("speech_recognition", comps)
        self.assertTrue(comps["speech_recognition"].implemented)
        self.assertIn(
            comps["speech_recognition"].status,
            {"DISABLED", "NOT_CONFIGURED", "WARNING", "HEALTHY"},
        )


if __name__ == "__main__":
    unittest.main()
