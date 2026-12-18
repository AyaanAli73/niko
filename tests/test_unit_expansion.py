"""Tests for hardware measurement units without silent conversion & SAPI plain-text compatibility."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.voice.normalizer import SpeechNormalizer


class TestUnitExpansion(unittest.TestCase):
    def test_english_and_hindi_units_preserve_value_and_distinct_units(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            norm = SpeechNormalizer(config=snap.config, project_root=Path("."))
            self.assertEqual(norm.normalize("8 GB RAM", language="en").speech_ready_text, "eight gigabytes ram")
            self.assertEqual(norm.normalize("500 ms", language="en").speech_ready_text, "five hundred milliseconds")
            self.assertEqual(
                norm.normalize("CPU temperature 60°C", language="en").speech_ready_text,
                "C P U temperature sixty degrees Celsius",
            )
            self.assertIn("forty-five megabits per second", norm.normalize("45 Mbps", language="en").speech_ready_text)
            self.assertIn("forty-five megabytes", norm.normalize("45 MB", language="en").speech_ready_text)
            self.assertIn("sixteen mebibytes", norm.normalize("16 MiB", language="en").speech_ready_text)
            self.assertIn("आठ गीगाबाइट", norm.normalize("8 GB रैम", language="hi").speech_ready_text)

            # SAPI build_speech_plan keeps plain English text (never injects IPA)
            plan = norm.build_speech_plan("1.5 GB", language="en", provider_id="windows_sapi")
            self.assertEqual(plan.speech_ready_text, "one point five gigabytes")
            self.assertEqual(plan.segments[0].phoneme_sequence, "")
        finally:
            app.shutdown()
