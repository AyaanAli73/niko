"""Tests for controlled phrase-first Roman Hindi conversion, variants, & personal name safety."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.voice.normalizer import SpeechNormalizer


class TestRomanHindi(unittest.TestCase):
    def test_variants_contextual_main_and_personal_name_protection(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            norm = SpeechNormalizer(config=snap.config, project_root=Path("."))
            # Variants nahi/nahin, hoon/hun, chalis/chaalis
            v1 = norm.normalize("Main tayyar hoon, nahi hua, chalis.", language="hinglish").speech_ready_text
            self.assertIn("मैं तैयार हूँ", v1)
            self.assertIn("नहीं हुआ", v1)
            self.assertIn("चालीस", v1)

            v2 = norm.normalize("Tayyar hun, nahin hua, chaalis.", language="hinglish").speech_ready_text
            self.assertIn("तैयार हूँ", v2)
            self.assertIn("नहीं हुआ", v2)
            self.assertIn("चालीस", v2)

            # Ambiguous English 'main function' stays English
            en_main = norm.normalize("Check the main function.", language="en").speech_ready_text
            self.assertNotIn("मैं", en_main)
            self.assertIn("main function", en_main.lower())

            # Unknown personal name inside Hinglish / English stays untouched cleanly
            named = norm.normalize('Message for "Rohan Malhotra" taiyar hai.', language="hinglish").speech_ready_text
            self.assertIn("Rohan Malhotra", named)
            self.assertIn("तैयार है", named)
        finally:
            app.shutdown()
