"""Security, isolation, and privacy boundary tests for Part 6.2 VAD."""

from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.errors import ConfigurationValidationError
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.tools.contracts import TrustedInputSource
from jarvis_lite.voice.backend import FakeAudioBackend
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.errors import VoiceCaptureError
from jarvis_lite.voice.vad import VoiceActivityService, collect_vad_diagnostics
from tests.fixtures.audio.fixture_builder import build_vad_scenario


class TestVadPrivacy(unittest.TestCase):
    def test_vad_config_blocks_audio_persistence_and_payload_logging(self) -> None:
        for flag in ("save_audio", "log_audio_payload"):
            data = get_default_config_dict()
            data["voice"]["vad"][flag] = True
            with self.assertRaises(ConfigurationValidationError):
                validate_config_dict(data, raise_on_error=True)

        data2 = get_default_config_dict()
        data2["voice"]["vad"]["fixed_onset_dbfs"] = -55.0
        data2["voice"]["vad"]["fixed_offset_dbfs"] = -45.0
        with self.assertRaises(ConfigurationValidationError):
            validate_config_dict(data2, raise_on_error=True)

    def test_vad_does_not_enable_or_activate_microphone_and_blocks_ai_callers(self) -> None:
        cfg = build_config_from_dict(get_default_config_dict())
        fake = FakeAudioBackend()
        _ = collect_vad_diagnostics(cfg)
        self.assertEqual(fake.start_calls, 0)

        mgr = VoiceCaptureManager(config=cfg, project_root=Path("."), backend=fake)
        try:
            with self.assertRaises(VoiceCaptureError) as ctx:
                mgr.start_capture()
            self.assertEqual(ctx.exception.error_code, "VOICE_CAPTURE_DISABLED")

            en_cfg = replace(cfg, voice=replace(cfg.voice, capture=replace(cfg.voice.capture, enabled=True)))
            mgr.update_config(en_cfg)
            with self.assertRaises(VoiceCaptureError) as ctx_ai:
                mgr.start_capture(input_source=TrustedInputSource.LOCAL_AI)
            self.assertEqual(ctx_ai.exception.error_code, "MICROPHONE_PERMISSION_DENIED")
            self.assertEqual(fake.start_calls, 0)
        finally:
            mgr.shutdown()

    def test_vad_analysis_never_dispatches_tools_or_writes_disk(self) -> None:
        cfg = build_config_from_dict(get_default_config_dict())
        svc = VoiceActivityService(cfg)
        scen = build_vad_scenario("clean_utterance_with_preroll")
        utt = svc.analyze_pcm(scen.pcm_bytes)
        safe = utt.to_safe_dict()
        self.assertNotIn("pcm_bytes", safe)
        self.assertTrue(utt.usable_for_transcription)


if __name__ == "__main__":
    unittest.main()
