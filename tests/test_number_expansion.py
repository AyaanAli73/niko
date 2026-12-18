"""Tests for exact English number expansion, decimals, grouping styles, ordinals, & semantic numbers."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.voice.normalizer import SpeechNormalizer
from jarvis_lite.voice.text_normalization.english_numbers import (
    int_to_english_words,
    numeric_string_to_english,
    ordinal_to_english_words,
)


class TestNumberExpansion(unittest.TestCase):
    def test_exact_integers_and_decimals_without_float_loss(self) -> None:
        self.assertEqual(int_to_english_words(0), "zero")
        self.assertEqual(int_to_english_words(21), "twenty-one")
        self.assertEqual(int_to_english_words(105, english_style="british"), "one hundred and five")
        self.assertEqual(int_to_english_words(105, english_style="american"), "one hundred five")
        self.assertEqual(int_to_english_words(1500), "one thousand five hundred")
        self.assertEqual(numeric_string_to_english("2.75"), "two point seven five")
        self.assertEqual(numeric_string_to_english("0.050"), "zero point zero five zero")
        self.assertEqual(numeric_string_to_english("-10"), "minus ten")
        self.assertEqual(numeric_string_to_english("45", is_percentage=True), "forty-five percent")
        self.assertEqual(numeric_string_to_english("007"), "zero zero seven")

    def test_ordinals_and_indian_vs_international_grouping(self) -> None:
        self.assertEqual(ordinal_to_english_words(1), "first")
        self.assertEqual(ordinal_to_english_words(2), "second")
        self.assertEqual(ordinal_to_english_words(3), "third")
        self.assertEqual(ordinal_to_english_words(21), "twenty-first")
        self.assertEqual(int_to_english_words(1000000, numeric_style="international"), "one million")
        self.assertEqual(int_to_english_words(1000000, numeric_style="indian"), "ten lakh")

    def test_semantic_versions_ipv4_and_filenames_stay_distinct(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            norm = SpeechNormalizer(config=snap.config, project_root=Path("."))
            ver = norm.normalize("Python 3.14.4 is installed.", language="en")
            self.assertIn("three point fourteen point four", ver.speech_ready_text)
            ip = norm.normalize("Router 192.168.1.1 failed.", language="en")
            self.assertIn("one nine two dot one six eight dot one dot one", ip.speech_ready_text)
            fn = norm.normalize("Check Report_2026.pdf next.", language="en")
            self.assertIn("Report 2026 dot P D F", fn.speech_ready_text)
        finally:
            app.shutdown()
