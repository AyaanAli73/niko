"""Tests for TTS heavy-worker coordination with Whisper/Qwen and single-flight gating."""

from __future__ import annotations

import threading
import unittest
from pathlib import Path

from niko.brain.local_model.resource_policy import HeavyWorkerCoordinator
from niko.core.application import NikoApplication
from niko.core.resource_budget import ResourceBudgetManager
from niko.voice.synthesis.errors import TtsError
from niko.voice.synthesis.kokoro_provider import BaseTtsProvider
from niko.voice.synthesis.models import SpeechRequest, SpeechResult, TtsSynthesisStatus
from niko.voice.synthesis.resource_policy import acquire_tts_worker_resources
from niko.voice.tts import SpeechSynthesisService


class _SlowProvider(BaseTtsProvider):
    provider_id = "kokoro_onnx"

    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()

    def is_available(self, *, language: str | None = None) -> bool:
        return True

    def synthesize(self, request: SpeechRequest) -> SpeechResult:
        self.started.set()
        self.release.wait(timeout=2.0)
        return SpeechResult(
            request_id=request.request_id,
            provider_id=self.provider_id,
            model_id="slow",
            voice_id="bm_george",
            language=request.requested_language,
            status=TtsSynthesisStatus.SYNTHESIZED,
        )


class TestTtsResources(unittest.TestCase):
    def test_heavy_worker_exclusion_between_whisper_and_kokoro(self) -> None:
        app = NikoApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            coord = HeavyWorkerCoordinator()
            self.assertTrue(coord.try_acquire("whisper_stt"))
            try:
                with self.assertRaises(TtsError) as ctx:
                    acquire_tts_worker_resources(
                        config=snap.config,
                        budget_manager=budget,
                        owner_id="kokoro_onnx",
                        coordinator=coord,
                    )
                self.assertEqual(ctx.exception.error_code, "TTS_RESOURCE_BLOCKED")
            finally:
                coord.release("whisper_stt")
        finally:
            app.shutdown()

    def test_concurrent_tts_requests_rejected_cleanly(self) -> None:
        app = NikoApplication(project_root=Path("."))
        snap = app.initialize(runtime_overrides={"voice": {"tts": {"enabled": True, "provider": "kokoro_onnx"}}})
        try:
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            slow = _SlowProvider()
            svc = SpeechSynthesisService(
                config=snap.config,
                project_root=Path("."),
                budget_manager=budget,
                kokoro_provider=slow,
            )
            t = threading.Thread(target=svc.speak_text, args=("First sentence",), kwargs={"play": False})
            t.start()
            self.assertTrue(slow.started.wait(timeout=2.0))
            blocked = svc.speak_text("Second sentence", play=False)
            self.assertEqual(blocked.status, TtsSynthesisStatus.RESOURCE_BLOCKED)
            self.assertEqual(blocked.error_code, "TTS_RESOURCE_BLOCKED")
            slow.release.set()
            t.join(timeout=2.0)
            svc.shutdown()
        finally:
            app.shutdown()
