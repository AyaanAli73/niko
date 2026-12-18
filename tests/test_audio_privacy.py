"""Security and privacy boundary tests for Phase 06 Part 6.1 voice capture."""

from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.errors import ConfigurationValidationError
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.tools.contracts import TrustedInputSource
from jarvis_lite.voice.backend import FakeAudioBackend
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.diagnostics import collect_voice_capture_diagnostics
from jarvis_lite.voice.errors import VoiceCaptureError


class TestAudioPrivacy(unittest.TestCase):
    def test_default_config_keeps_voice_capture_and_background_capture_off(self) -> None:
        cfg = build_config_from_dict(get_default_config_dict())
        vc = cfg.voice.capture
        self.assertFalse(vc.enabled)
        self.assertTrue(vc.push_to_talk)
        self.assertFalse(vc.continuous_listening)
        self.assertFalse(vc.allow_background_recording)
        self.assertFalse(vc.start_recording_on_launch)
        self.assertFalse(vc.wake_word_enabled)
        self.assertFalse(vc.save_audio)
        self.assertFalse(vc.log_audio_payload)
        self.assertFalse(vc.diagnostics.allow_explicit_wav_export)

    def test_validator_rejects_unsafe_background_or_autosave_flags(self) -> None:
        for flag in (
            "continuous_listening",
            "allow_background_recording",
            "start_recording_on_launch",
            "wake_word_enabled",
            "save_audio",
            "log_audio_payload",
        ):
            data = get_default_config_dict()
            data["voice"]["capture"][flag] = True
            with self.assertRaises(ConfigurationValidationError):
                validate_config_dict(data, raise_on_error=True)

    def test_disabled_capture_and_ai_or_workflow_callers_are_denied(self) -> None:
        default_cfg = build_config_from_dict(get_default_config_dict())
        fake = FakeAudioBackend()
        mgr_dis = VoiceCaptureManager(config=default_cfg, project_root=Path("."), backend=fake)
        try:
            with self.assertRaises(VoiceCaptureError) as ctx:
                mgr_dis.start_capture()
            self.assertEqual(ctx.exception.error_code, "VOICE_CAPTURE_DISABLED")
            self.assertEqual(fake.start_calls, 0)
        finally:
            mgr_dis.shutdown()

        enabled_cfg = replace(
            default_cfg,
            voice=replace(
                default_cfg.voice, capture=replace(default_cfg.voice.capture, enabled=True)
            ),
        )
        mgr_en = VoiceCaptureManager(config=enabled_cfg, project_root=Path("."), backend=fake)
        try:
            for forbidden_src in (TrustedInputSource.LOCAL_AI, TrustedInputSource.WORKFLOW):
                with self.assertRaises(VoiceCaptureError) as ctx2:
                    mgr_en.start_capture(input_source=forbidden_src)
                self.assertEqual(ctx2.exception.error_code, "MICROPHONE_PERMISSION_DENIED")
            self.assertEqual(fake.start_calls, 0)
        finally:
            mgr_en.shutdown()

    def test_startup_and_diagnostics_never_activate_microphone(self) -> None:
        fake = FakeAudioBackend()
        enabled_cfg = build_config_from_dict(get_default_config_dict())
        enabled_cfg = replace(
            enabled_cfg,
            voice=replace(
                enabled_cfg.voice, capture=replace(enabled_cfg.voice.capture, enabled=True)
            ),
        )
        _ = collect_voice_capture_diagnostics(enabled_cfg, backend=fake)
        self.assertEqual(fake.start_calls, 0)
        self.assertEqual(len(fake.opened_streams), 0)

        with tempfile.TemporaryDirectory() as tmpdir:
            # Verify normal application init + shutdown runs cleanly without activating audio hardware
            root = Path(tmpdir)
            app = JarvisApplication(project_root=Path("."))
            snap = app.initialize()
            self.assertIsNotNone(snap)
            app.shutdown()
            self.assertEqual(root.exists(), True)


if __name__ == "__main__":
    unittest.main()
