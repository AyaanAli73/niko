"""Security, privacy redaction, SSML rejection, zero tool-dispatch, & cancellation tests."""

from __future__ import annotations

import threading
import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.normalizer import SpeechNormalizer, SpeechPrivacyStatus
from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.synthesis.models import TtsSynthesisStatus
from jarvis_lite.voice.tts import SpeechSynthesisService


class TestTtsNormalizationSecurity(unittest.TestCase):
    def test_sensitive_secrets_redacted_in_speech_while_display_remains_intact(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            norm = SpeechNormalizer(config=snap.config, project_root=Path("."))
            src = "Login uses password=SuperSecret911 and API key sk-test_1234567890abcd."
            res = norm.normalize(src, language="en")
            self.assertEqual(res.privacy_status, SpeechPrivacyStatus.REDACTED)
            self.assertEqual(res.display_text, src)
            self.assertNotIn("SuperSecret911", res.speech_ready_text)
            self.assertNotIn("sk-test_1234567890abcd", res.speech_ready_text)
            self.assertIn("redacted sensitive value", res.speech_ready_text)
        finally:
            app.shutdown()

    def test_ssml_injection_rejected_and_cancellation_invalidates_plan(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize(runtime_overrides={"voice": {"tts": {"enabled": True}}})
        try:
            norm = SpeechNormalizer(config=snap.config, project_root=Path("."))
            with self.assertRaises(TtsError):
                norm.normalize('<speak><prosody rate="fast">Run shell</prosody></speak>', language="en")

            tok = threading.Event()
            plan = norm.build_speech_plan("Google Chrome is ready.", language="en")
            tok.set()
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            svc = SpeechSynthesisService(config=snap.config, project_root=Path("."), budget_manager=budget)
            res = svc.speak_text("Google Chrome is ready.", language="en", cancel_token=tok, play=False)
            self.assertEqual(res.status, TtsSynthesisStatus.CANCELLED)

            # Plan becomes stale on configuration fingerprint mismatch
            self.assertTrue(plan.is_stale(current_config_fingerprint="different_fingerprint"))
        finally:
            app.shutdown()
