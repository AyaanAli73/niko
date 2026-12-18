"""Comprehensive tests for Hindi 0-99 irregular lexical forms, Indian grouping, & Devanagari digits."""

from __future__ import annotations

import unittest

from jarvis_lite.voice.text_normalization.hindi_numbers import (
    HINDI_0_TO_100,
    int_to_hindi_words,
    numeric_string_to_hindi,
)


class TestHindiNumberExpansion(unittest.TestCase):
    def test_all_integers_0_to_100_are_distinct_non_empty_devanagari(self) -> None:
        self.assertEqual(len(HINDI_0_TO_100), 101)
        self.assertEqual(len(set(HINDI_0_TO_100)), 101)
        for n in range(101):
            word = int_to_hindi_words(n)
            self.assertEqual(word, HINDI_0_TO_100[n])
            self.assertTrue(word)

        self.assertEqual(int_to_hindi_words(0), "शून्य")
        self.assertEqual(int_to_hindi_words(19), "उन्नीस")
        self.assertEqual(int_to_hindi_words(29), "उनतीस")
        self.assertEqual(int_to_hindi_words(49), "उनचास")
        self.assertEqual(int_to_hindi_words(75), "पचहत्तर")
        self.assertEqual(int_to_hindi_words(89), "नवासी")
        self.assertEqual(int_to_hindi_words(99), "निन्यानवे")

    def test_indian_grouping_decimals_and_devanagari_digits(self) -> None:
        self.assertEqual(int_to_hindi_words(1000, style="indian"), "एक हज़ार")
        self.assertEqual(int_to_hindi_words(10000, style="indian"), "दस हज़ार")
        self.assertEqual(int_to_hindi_words(100000, style="indian"), "एक लाख")
        self.assertEqual(int_to_hindi_words(250000, style="indian"), "दो लाख पचास हज़ार")
        self.assertEqual(int_to_hindi_words(10000000, style="indian"), "एक करोड़")
        self.assertEqual(numeric_string_to_hindi("४०", is_percentage=True), "चालीस प्रतिशत")
        self.assertEqual(numeric_string_to_hindi("1.5"), "एक दशमलव पाँच")
        self.assertEqual(numeric_string_to_hindi("0.05"), "शून्य दशमलव शून्य पाँच")
        self.assertEqual(numeric_string_to_hindi("-5"), "माइनस पाँच")
