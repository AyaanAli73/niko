"""Tests for code-switching strategies, segment boundaries, pause stitching, & fallback safety."""

from __future__ import annotations

import struct
import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.normalizer import CodeSwitchingStrategy, SpeechNormalizer
from jarvis_lite.voice.synthesis.kokoro_provider import BaseTtsProvider
from jarvis_lite.voice.synthesis.models import SpeechRequest, SpeechResult, TtsSynthesisStatus
from jarvis_lite.voice.synthesis.waveform_validation import validate_pcm16_waveform
from jarvis_lite.voice.tts import SpeechSynthesisService


class _DualLangFakeProvider(BaseTtsProvider):
    provider_id = "kokoro_onnx"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def is_available(self, *, language: str | None = None) -> bool:
        return True

    def synthesize(self, request: SpeechRequest) -> SpeechResult:
        self.calls.append((request.requested_language, request.text))
        pcm = struct.pack("<2400h", *([100] * 2400))
        wf = validate_pcm16_waveform(pcm, sample_rate=24000, channels=1, max_seconds=30.0)
        return SpeechResult(
            request_id=request.request_id,
            provider_id="kokoro_onnx",
            model_id="fake-kokoro",
            voice_id=request.voice_id or ("hm_omega" if request.requested_language.startswith("hi") else "bm_george"),
            language=request.requested_language,
            status=TtsSynthesisStatus.SYNTHESIZED,
            sample_rate=24000,
            channels=1,
            audio_frame_count=2400,
            audio_duration_ms=100.0,
            waveform=wf,
        )


class TestCodeSwitching(unittest.TestCase):
    def test_strategy_selection_and_segmented_source_ordering(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            norm = SpeechNormalizer(config=snap.config, project_root=Path("."))
            # Strategy A: isolated Chrome inside Hindi stays unified hindi_dominant
            hd = norm.normalize("Sir, Chrome khul gaya hai.", language="hinglish", strategy_override="hindi_dominant")
            self.assertEqual(hd.selected_strategy, CodeSwitchingStrategy.HINDI_DOMINANT)
            self.assertEqual(len(hd.segments), 1)
            self.assertEqual(hd.segments[0].language, "hi-in")

            # Strategy C disabled by default when allow_experimental_mixed_phonemes = false -> falls back to hindi_dominant
            mx = norm.normalize("Sir, Chrome khul gaya hai.", language="hinglish", strategy_override="mixed_phonemes")
            self.assertEqual(mx.selected_strategy, CodeSwitchingStrategy.HINDI_DOMINANT)

            # Strategy D: segmented keeps EN and HI clause ordering
            seg = norm.normalize(
                "Google Chrome is ready. अब आप सर्च कर सकते हैं।",
                language="hinglish",
                strategy_override="segmented",
            )
            self.assertEqual(seg.selected_strategy, CodeSwitchingStrategy.SEGMENTED)
            self.assertEqual(len(seg.segments), 2)
            self.assertEqual(seg.segments[0].language, "en-gb")
            self.assertEqual(seg.segments[1].language, "hi-in")
            self.assertGreater(seg.segments[0].pause_after_ms, 0)
            self.assertEqual(seg.segments[1].pause_after_ms, 0)
        finally:
            app.shutdown()

    def test_multi_segment_service_synthesis_stitches_bounded_pause(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize(
            runtime_overrides={
                "voice": {
                    "tts": {
                        "enabled": True,
                        "provider": "kokoro_onnx",
                        "code_switching": {"strategy": "segmented", "segment_pause_ms": 100},
                    }
                }
            }
        )
        try:
            fake = _DualLangFakeProvider()
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            svc = SpeechSynthesisService(
                config=snap.config,
                project_root=Path("."),
                budget_manager=budget,
                kokoro_provider=fake,
            )
            res = svc.speak_text("Google Chrome is ready. अब आप सर्च कर सकते हैं।", language="hinglish", play=False)
            self.assertEqual(res.status, TtsSynthesisStatus.SYNTHESIZED)
            self.assertEqual(res.segment_count, 2)
            self.assertEqual(len(fake.calls), 2)
            # 100ms + 100ms pause + 100ms = 300ms
            self.assertAlmostEqual(res.audio_duration_ms, 300.0, delta=1.0)
        finally:
            app.shutdown()
