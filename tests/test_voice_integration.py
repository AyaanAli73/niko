"""Integration tests wiring commands, deterministic routing, doctor, and lifecycle cleanup."""

from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path

from jarvis_lite.brain.models import RoutingDecisionStatus
from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from jarvis_lite.voice.backend import FakeAudioBackend
from jarvis_lite.voice.capture import VoiceCaptureManager
from tests.fixtures.audio.fixture_builder import generate_sine_pcm


class TestVoiceIntegration(unittest.TestCase):
    def test_command_pipeline_list_select_test_discard_and_future_stt_preserved(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        app.initialize()
        try:
            svc = app.command_service
            cfg = app.snapshot.config
            enabled_cfg = replace(
                cfg, voice=replace(cfg.voice, capture=replace(cfg.voice.capture, enabled=True))
            )
            fake = FakeAudioBackend(
                auto_push_chunks=[(generate_sine_pcm(duration_seconds=0.5), False)]
            )
            mgr = VoiceCaptureManager(config=enabled_cfg, project_root=Path("."), backend=fake)
            svc._services["voice_capture"] = mgr

            # 1. Read-only discovery via Hinglish/Hindi/English deterministic router
            for phrase in ("list microphones", "microphone devices dikhao", "माइक्रोफोन दिखाओ"):
                r = svc.process_text(phrase)
                self.assertEqual(r.status, CommandResultStatus.SUCCESS)
                self.assertEqual(r.command_id, "voice.list_mics")
                self.assertEqual(fake.start_calls, 0)

            # 2. Voice status query
            st = svc.process_text("current microphone batao")
            self.assertEqual(st.status, CommandResultStatus.SUCCESS)
            self.assertEqual(st.command_id, "voice.status")

            # 3. Select mic & use default
            sel = svc.process_text("select microphone 0")
            self.assertEqual(sel.status, CommandResultStatus.SUCCESS)
            self.assertEqual(sel.command_id, "voice.select_mic")

            # 4. Disabled by default refuses start recording cleanly; then enable opt-in and verify capture flow
            dis_start = svc.process_text("start recording")
            self.assertEqual(dis_start.status, CommandResultStatus.NOT_AVAILABLE)
            self.assertEqual(dis_start.error_code, "VOICE_CAPTURE_DISABLED")

            app._config_manager._snapshot = replace(app.snapshot, config=enabled_cfg)
            s_start = svc.process_text("start recording")
            self.assertEqual(s_start.status, CommandResultStatus.SUCCESS)
            s_stop = svc.process_text("stop recording")
            self.assertEqual(s_stop.status, CommandResultStatus.SUCCESS)
            self.assertNotIn("pcm_bytes", s_stop.data)

            s_disc = svc.process_text("recording discard karo")
            self.assertEqual(s_disc.status, CommandResultStatus.SUCCESS)
            self.assertTrue(s_disc.data.get("discarded"))

            # 5. Continuous spoken command loop remains honest NOT_IMPLEMENTED until Part 6.4+
            stt = svc.process_text("listen to my voice")
            self.assertEqual(stt.status, CommandResultStatus.NOT_IMPLEMENTED)
            self.assertEqual(stt.command_id, "future.voice.stt")
        finally:
            app.shutdown()

    def test_doctor_reports_voice_capture_and_stt_status(self) -> None:
        report = run_health_check()
        comps = {c.identifier: c for c in report.components}
        self.assertIn("voice_capture", comps)
        self.assertTrue(comps["voice_capture"].implemented)
        self.assertIn("speech_recognition", comps)
        self.assertTrue(comps["speech_recognition"].implemented)
        self.assertIn(
            comps["speech_recognition"].status,
            {"DISABLED", "NOT_CONFIGURED", "WARNING", "HEALTHY"},
        )

    def test_routing_status_for_voice_commands(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        app.initialize()
        try:
            dec = app.command_service.route_only("list microphones")
            self.assertEqual(dec.status, RoutingDecisionStatus.MATCHED)
            self.assertEqual(dec.existing_command_id, "voice.list_mics")
        finally:
            app.shutdown()


if __name__ == "__main__":
    unittest.main()
