"""Privacy, security locks, SSML rejection, & CLI/doctor integration tests for Part 7.1 TTS."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.voice.synthesis.models import SpeechResult, TtsSynthesisStatus
from jarvis_lite.voice.synthesis.waveform_validation import validate_and_pack_waveform


class TestTtsPrivacyAndIntegration(unittest.TestCase):
    def test_unsafe_tts_config_overrides_rejected(self) -> None:
        unsafe = [
            {"voice": {"tts": {"automatic_downloads": True}}},
            {"voice": {"tts": {"cloud_fallback": True}}},
            {"voice": {"tts": {"save_audio": True}}},
            {"voice": {"tts": {"log_speech_text": True}}},
            {"voice": {"tts": {"allow_ssml_or_xml": True}}},
            {"voice": {"tts": {"kokoro": {"use_gpu": True}}}},
            {"voice": {"tts": {"kokoro": {"lazy_load": False}}}},
            {"voice": {"tts": {"kokoro": {"require_asset_verification": False}}}},
            {"voice": {"tts": {"playback": {"suspend_recognition": False}}}},
            {"voice": {"tts": {"playback": {"suspend_wakeword": False}}}},
            {"voice": {"tts": {"playback": {"modify_system_volume": True}}}},
        ]
        for ov in unsafe:
            app = JarvisApplication(project_root=Path("."))
            with self.assertRaises(Exception, msg=f"Expected config lock rejection for {ov}"):
                app.initialize(runtime_overrides=ov)

    def test_safe_dict_redacts_waveform_and_commands_route_cleanly(self) -> None:
        wf = validate_and_pack_waveform([0.05] * 1200)
        sr = SpeechResult(
            request_id="r1",
            provider_id="windows_sapi",
            model_id="sapi",
            voice_id="Microsoft David",
            language="en-us",
            status=TtsSynthesisStatus.SYNTHESIZED,
            sample_rate=wf.sample_rate,
            audio_frame_count=wf.frame_count,
            audio_duration_ms=wf.duration_ms,
            waveform=wf,
        )
        safe = sr.to_safe_dict()
        self.assertNotIn("waveform", safe)
        self.assertNotIn("pcm16_bytes", safe)

        app = JarvisApplication(project_root=Path("."))
        app.initialize()
        try:
            st = app.command_service.process_text("tts status")
            self.assertEqual(st.status, CommandResultStatus.SUCCESS)
            self.assertFalse(st.data["enabled"])

            lv = app.command_service.process_text("list voices")
            self.assertEqual(lv.status, CommandResultStatus.SUCCESS)
            self.assertGreaterEqual(len(lv.data["presets"]), 2)
        finally:
            app.shutdown()

    def test_inspect_tts_cli_runs_without_downloading_or_playing(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "scripts.inspect_tts", "--status", "--json"],
            cwd=".",
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        data = json.loads(proc.stdout)
        self.assertFalse(data["privacy_locks"]["automatic_downloads"])
        self.assertFalse(data["privacy_locks"]["save_audio"])
        self.assertFalse(data["privacy_locks"]["cloud_fallback"])
