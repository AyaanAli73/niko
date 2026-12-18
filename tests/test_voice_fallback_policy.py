"""Tests for STT fallback deadlines, single retry caps, and conflicting value clarification."""

from __future__ import annotations

import time
import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT
from jarvis_lite.voice.recognition.fallback_policy import (
    detect_critical_provider_conflict,
    evaluate_provider_fallback,
)
from jarvis_lite.voice.recognition.models import (
    RecognitionRequest,
    TranscriptResult,
    TranscriptStatus,
)
from jarvis_lite.voice.recognition.provider import FakeSpeechRecognitionProvider
from jarvis_lite.voice.recognition.recognition_service import SpeechRecognitionService


class TestVoiceFallbackPolicy(unittest.TestCase):
    def test_manual_policy_blocks_auto_fallback_and_verified_fallback_caps_retries(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap_manual = app.initialize()
        try:
            req = RecognitionRequest(pcm_bytes=b"\x01\x00" * 3200, audio_format=TARGET_CAPTURE_FORMAT)
            fail_res = TranscriptResult(
                transcript_id="t1",
                request_id="r1",
                capture_id="c1",
                utterance_id="u1",
                provider_id="whisper_cpp",
                model_id="m",
                runtime_version="r",
                status=TranscriptStatus.FAILED,
                requested_language="auto",
                error_code="STT_TIMEOUT",
            )
            fb_fake = FakeSpeechRecognitionProvider(config=snap_manual.config, raw_text="open notepad")
            # Even if enabled below, manual mode refuses auto fallback
            d1 = evaluate_provider_fallback(
                config=snap_manual.config,
                primary_result=fail_res,
                request=req,
                fallback_provider=fb_fake,
                attempt_number=0,
                deadline_monotonic=time.monotonic() + 10.0,
            )
            self.assertFalse(d1.allowed)
        finally:
            app.shutdown()

        app2 = JarvisApplication(project_root=Path("."))
        snap_fb = app2.initialize(
            runtime_overrides={
                "voice": {
                    "stt": {"enabled": True},
                    "providers": {"selection_mode": "verified_fallback", "automatic_fallback": True},
                }
            }
        )
        try:
            fb_fake = FakeSpeechRecognitionProvider(config=snap_fb.config, raw_text="open notepad")
            # Already executed action forbids fallback!
            d_exec = evaluate_provider_fallback(
                config=snap_fb.config,
                primary_result=fail_res,
                request=req,
                fallback_provider=fb_fake,
                attempt_number=0,
                deadline_monotonic=time.monotonic() + 10.0,
                command_already_executed=True,
            )
            self.assertFalse(d_exec.allowed)

            # Retry cap (=1) blocks attempt_number >= 1
            d_cap = evaluate_provider_fallback(
                config=snap_fb.config,
                primary_result=fail_res,
                request=req,
                fallback_provider=fb_fake,
                attempt_number=1,
                deadline_monotonic=time.monotonic() + 10.0,
            )
            self.assertFalse(d_cap.allowed)

            # End-to-end single fallback succeeds on verified technical failure
            primary_fail = FakeSpeechRecognitionProvider(
                config=snap_fb.config,
                error_code="STT_TIMEOUT",
                error_message="simulated timeout",
            )
            fb_fake_diff = FakeSpeechRecognitionProvider(config=snap_fb.config, raw_text="open notepad")
            fb_fake_diff.provider_id = "fake_vosk_en_us"
            budget = ResourceBudgetManager(snap_fb.config.performance, target_dir=Path("."))
            svc = SpeechRecognitionService(
                config=snap_fb.config,
                project_root=Path("."),
                budget_manager=budget,
                provider=primary_fail,
            )
            svc.set_fallback_provider(fb_fake_diff)
            out = svc.transcribe_request(
                RecognitionRequest(
                    pcm_bytes=b"\x20\x00" * 8000,
                    audio_format=TARGET_CAPTURE_FORMAT,
                    allow_temporary_wav=True,
                )
            )
            self.assertTrue(out.complete)
            self.assertEqual(out.raw_text, "open notepad")
            self.assertIn("FALLBACK_PROVIDER_USED", out.quality_flags)
        finally:
            app2.shutdown()

    def test_conflicting_critical_values_require_clarification(self) -> None:
        r1 = TranscriptResult(
            transcript_id="a", request_id="r", capture_id="c", utterance_id="u",
            provider_id="whisper_cpp", model_id="m", runtime_version="v",
            status=TranscriptStatus.TRANSCRIBED, requested_language="auto", raw_text="volume 40",
        )
        r2 = TranscriptResult(
            transcript_id="b", request_id="r", capture_id="c", utterance_id="u",
            provider_id="vosk_hi", model_id="m", runtime_version="v",
            status=TranscriptStatus.TRANSCRIBED, requested_language="auto", raw_text="volume 50",
        )
        conflict, msg = detect_critical_provider_conflict(r1, r2)
        self.assertTrue(conflict)
        self.assertIn("40", msg)
        self.assertIn("50", msg)
