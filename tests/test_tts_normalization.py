"""Tests for Part 7.2 core normalization pipeline, Unicode/Devanagari marks, & TTS service wiring."""

from __future__ import annotations

import struct
import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.normalizer import SpeechNormalizer, normalize_for_speech
from jarvis_lite.voice.synthesis.kokoro_provider import BaseTtsProvider
from jarvis_lite.voice.synthesis.models import SpeechRequest, SpeechResult, TtsSynthesisStatus
from jarvis_lite.voice.synthesis.waveform_validation import validate_pcm16_waveform
from jarvis_lite.voice.tts import SpeechSynthesisService


class _CapturingFakeProvider(BaseTtsProvider):
    provider_id = "kokoro_onnx"

    def __init__(self) -> None:
        self.seen_requests: list[SpeechRequest] = []

    def is_available(self, *, language: str | None = None) -> bool:
        return True

    def synthesize(self, request: SpeechRequest) -> SpeechResult:
        self.seen_requests.append(request)
        pcm = struct.pack("<2400h", *([120] * 2400))
        wf = validate_pcm16_waveform(pcm, sample_rate=24000, channels=1, max_seconds=30.0)
        return SpeechResult(
            request_id=request.request_id,
            provider_id="kokoro_onnx",
            model_id="fake-kokoro",
            voice_id=request.voice_id or "hm_omega",
            language=request.requested_language,
            status=TtsSynthesisStatus.SYNTHESIZED,
            sample_rate=24000,
            channels=1,
            audio_frame_count=2400,
            audio_duration_ms=100.0,
            phonemizer_used=f"fake:{request.requested_language}",
            waveform=wf,
        )


class TestTtsNormalization(unittest.TestCase):
    def test_original_text_immutable_and_combining_marks_preserved(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            src = "मैं आपकी मदद के लिए तैयार हूँ। Volume 40% hai."
            res = normalize_for_speech(src, config=snap.config, project_root=Path("."), language="hi")
            self.assertEqual(res.original_text, src)
            self.assertEqual(res.display_text, src)
            self.assertIn("मैं आपकी मदद के लिए तैयार हूँ", res.speech_ready_text)
            self.assertIn("चालीस प्रतिशत है", res.speech_ready_text)
            self.assertGreaterEqual(len(res.edits), 1)
        finally:
            app.shutdown()

    def test_speech_synthesis_service_applies_normalization_before_provider(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize(runtime_overrides={"voice": {"tts": {"enabled": True, "provider": "kokoro_onnx"}}})
        try:
            fake = _CapturingFakeProvider()
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            svc = SpeechSynthesisService(
                config=snap.config,
                project_root=Path("."),
                budget_manager=budget,
                kokoro_provider=fake,
            )
            res = svc.speak_text("8 GB RAM installed.", language="en", play=False)
            self.assertEqual(res.status, TtsSynthesisStatus.SYNTHESIZED)
            self.assertTrue(res.normalized_applied)
            self.assertEqual(len(fake.seen_requests), 1)
            self.assertIn("eight gigabytes ram", fake.seen_requests[0].text)
        finally:
            app.shutdown()

    def test_speech_plan_metadata_safe_without_raw_text(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            norm = SpeechNormalizer(config=snap.config, project_root=Path("."))
            plan = norm.build_speech_plan("Python 3.14.4 installed.", language="en")
            safe = plan.to_safe_dict()
            self.assertNotIn("Python 3.14.4", str(safe))
            self.assertEqual(safe["semantic_validation_status"], "VERIFIED")
        finally:
            app.shutdown()
