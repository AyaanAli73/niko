"""Tests for dates, times (12 AM/PM, ambiguous dates) & exact INR/USD currency expansion."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.voice.normalizer import ResponseStatusMetadata, SpeechNormalizer


class TestDateTimeAndCurrencyExpansion(unittest.TestCase):
    def test_dates_times_and_ambiguous_slash_protection(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            norm = SpeechNormalizer(config=snap.config, project_root=Path("."))
            self.assertIn("ten thirty P M", norm.normalize("10:30 PM", language="en").speech_ready_text)
            self.assertIn("twelve A M", norm.normalize("12:00 AM", language="en").speech_ready_text)
            self.assertIn("twelve P M", norm.normalize("12:00 PM", language="en").speech_ready_text)
            self.assertEqual(
                norm.normalize("14 December 2026", language="en").speech_ready_text,
                "fourteenth of December, twenty twenty-six",
            )
            self.assertEqual(
                norm.normalize("14 दिसंबर 2026", language="hi").speech_ready_text,
                "चौदह दिसंबर दो हज़ार छब्बीस",
            )
            # Ambiguous 03/04/2026 stays literal without trusted hint
            amb = norm.normalize("Date 03/04/2026 check.", language="en").speech_ready_text
            self.assertIn("03/04/2026", amb)
            # Explicit metadata hint unlocks dmy expansion cleanly
            dmy = norm.normalize(
                "Date 03/04/2026 check.",
                language="en",
                metadata=ResponseStatusMetadata(date_format_hint="dmy"),
            ).speech_ready_text
            self.assertIn("third of April, twenty twenty-six", dmy)
        finally:
            app.shutdown()

    def test_currency_preserves_exact_values_without_fx_conversion(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            norm = SpeechNormalizer(config=snap.config, project_root=Path("."))
            self.assertEqual(norm.normalize("₹500", language="en").speech_ready_text, "five hundred rupees")
            self.assertEqual(norm.normalize("₹1,500", language="en").speech_ready_text, "one thousand five hundred rupees")
            self.assertEqual(norm.normalize("₹1,500", language="hi").speech_ready_text, "एक हज़ार पाँच सौ रुपये")
            self.assertEqual(norm.normalize("₹25.50", language="hi").speech_ready_text, "पच्चीस रुपये और पचास पैसे")
            self.assertEqual(norm.normalize("$100", language="en").speech_ready_text, "one hundred dollars")
        finally:
            app.shutdown()
