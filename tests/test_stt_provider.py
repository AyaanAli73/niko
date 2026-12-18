"""Tests for Disabled, Fake, and WhisperCpp SpeechRecognition providers."""

from __future__ import annotations

import dataclasses
import math
import struct
import tempfile
import unittest
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT
from jarvis_lite.voice.recognition.models import (
    RecognitionRequest,
    SttLifecycleState,
    TranscriptStatus,
)
from jarvis_lite.voice.recognition.provider import (
    DisabledSpeechProvider,
    FakeSpeechRecognitionProvider,
    WhisperCppProvider,
)


def _tone_pcm(seconds: float = 0.6) -> bytes:
    n = int(round(seconds * 16000))
    return struct.pack(
        f"<{n}h",
        *(int(3000 * math.sin(2.0 * math.pi * 440.0 * i / 16000.0)) for i in range(n)),
    )


class TestSttProvider(unittest.TestCase):
    def setUp(self) -> None:
        self._cfg = ConfigurationManager().load().config

    def test_disabled_provider_returns_disabled_error(self) -> None:
        prov = DisabledSpeechProvider()
        self.assertFalse(prov.is_available())
        res = prov.transcribe(RecognitionRequest(pcm_bytes=_tone_pcm()))
        self.assertEqual(res.status, TranscriptStatus.FAILED)
        self.assertEqual(res.error_code, "STT_DISABLED")
        self.assertTrue(res.preview_only)

    def test_fake_provider_transcribes_and_records_lifecycle(self) -> None:
        eff = dataclasses.replace(
            self._cfg,
            voice=dataclasses.replace(
                self._cfg.voice,
                stt=dataclasses.replace(
                    self._cfg.voice.stt,
                    enabled=True,
                    privacy=dataclasses.replace(self._cfg.voice.stt.privacy, allow_temporary_wav=True),
                ),
            ),
        )
        prov = FakeSpeechRecognitionProvider(
            config=eff,
            raw_text="chrome open karo",
            detected_language="hi",
            no_speech_prob=0.05,
            avg_logprob=-0.25,
        )
        states: list[SttLifecycleState] = []
        res = prov.transcribe(
            RecognitionRequest(pcm_bytes=_tone_pcm(), audio_format=TARGET_CAPTURE_FORMAT, requested_language="auto"),
            on_state_change=states.append,
        )
        self.assertEqual(res.status, TranscriptStatus.TRANSCRIBED)
        self.assertEqual(res.raw_text, "chrome open karo")
        self.assertEqual(res.detected_language, "hi")
        self.assertIn(SttLifecycleState.VALIDATING_AUDIO, states)
        self.assertIn(SttLifecycleState.TRANSCRIBING, states)
        self.assertIn(SttLifecycleState.COMPLETED, states)
        self.assertEqual(res.cleanup_status, "cleaned")

    def test_whisper_provider_missing_assets_fails_honestly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            eff = dataclasses.replace(
                self._cfg,
                voice=dataclasses.replace(
                    self._cfg.voice,
                    stt=dataclasses.replace(self._cfg.voice.stt, enabled=True),
                ),
            )
            budget = ResourceBudgetManager(eff.performance, target_dir=root)
            prov = WhisperCppProvider(config=eff, project_root=root, budget_manager=budget)
            self.assertFalse(prov.is_available())
            res = prov.transcribe(RecognitionRequest(pcm_bytes=_tone_pcm()))
            self.assertEqual(res.status, TranscriptStatus.FAILED)
            self.assertIn(res.error_code, {"STT_ASSETS_MISSING", "STT_RUNTIME_MISSING"})


if __name__ == "__main__":
    unittest.main()
