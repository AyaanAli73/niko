"""Tests for Windows SAPI desktop fallback, missing Hindi voice honesty, & text-only fallback."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.synthesis.kokoro_provider import BaseTtsProvider
from jarvis_lite.voice.synthesis.models import SpeechRequest, SpeechResult, TtsSynthesisStatus
from jarvis_lite.voice.synthesis.sapi_provider import (
    SapiVoiceInfo,
    WindowsSapiProvider,
    probe_sapi_availability,
)
from jarvis_lite.voice.tts import SpeechSynthesisService


class _UnavailableKokoroStub(BaseTtsProvider):
    provider_id = "kokoro_onnx"

    def is_available(self, *, language: str | None = None) -> bool:
        return False

    def synthesize(self, request: SpeechRequest) -> SpeechResult:
        return SpeechResult(
            request_id=request.request_id,
            provider_id="kokoro_onnx",
            model_id="kokoro-82m-v1.0-onnx-quantized",
            voice_id="hm_omega",
            language=request.requested_language,
            status=TtsSynthesisStatus.ASSETS_MISSING,
            error_code="TTS_ASSETS_MISSING",
            message="Stubbed missing Kokoro assets for deterministic fallback verification.",
        )


class TestSapiProvider(unittest.TestCase):
    def test_real_windows_sapi_enumeration_and_hindi_refusal(self) -> None:
        ok, voices, _note = probe_sapi_availability()
        self.assertTrue(ok)
        self.assertGreaterEqual(len(voices), 1)
        # Host Windows typically lacks Hindi desktop SAPI voice; confirm honest handling either way
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize(runtime_overrides={"voice": {"tts": {"enabled": True, "provider": "windows_sapi"}}})
        try:
            sapi = WindowsSapiProvider(config=snap.config)
            res_en = sapi.synthesize(
                SpeechRequest(request_id="s1", text="Good morning, sir.", requested_language="en-us")
            )
            self.assertEqual(res_en.status, TtsSynthesisStatus.SYNTHESIZED)
            self.assertEqual(res_en.sample_rate, 22050)
            self.assertGreater(res_en.audio_duration_ms, 200.0)
            self.assertIsNotNone(res_en.waveform)

            if not any(v.is_hindi for v in voices):
                res_hi = sapi.synthesize(
                    SpeechRequest(request_id="s2", text="नमस्ते सर।", requested_language="hi-in")
                )
                self.assertEqual(res_hi.error_code, "TTS_HINDI_SAPI_UNAVAILABLE")
                self.assertIsNone(res_hi.waveform)
        finally:
            app.shutdown()

    def test_missing_hindi_sapi_falls_back_to_text_only_in_auto_mode(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize(runtime_overrides={"voice": {"tts": {"enabled": True, "provider": "auto"}}})
        try:
            en_only_sapi = WindowsSapiProvider(
                config=snap.config,
                voice_enumerator=lambda: (
                    True,
                    [SapiVoiceInfo("david", "Microsoft David Desktop", "409", "Male", True, False)],
                    "mocked EN only",
                ),
            )
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            svc = SpeechSynthesisService(
                config=snap.config,
                project_root=Path("."),
                budget_manager=budget,
                kokoro_provider=_UnavailableKokoroStub(),
                sapi_provider=en_only_sapi,
            )
            res_hi = svc.speak_text("नमस्ते सर।", language="hi-in", play=False)
            self.assertTrue(res_hi.fallback_used)
            self.assertEqual(res_hi.provider_id, "text_only")
            self.assertIsNone(res_hi.waveform)
        finally:
            app.shutdown()
