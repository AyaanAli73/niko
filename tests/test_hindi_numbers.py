"""Tests for irregular Hindi (0-100), Devanagari digits, auxiliary 'do' disambiguation, and ordinals."""

from __future__ import annotations

import unittest

from jarvis_lite.voice.normalization.models import NormalizationStatus
from jarvis_lite.voice.transcript_normalizer import VoiceTranscriptNormalizer


class TestHindiNumbersAndOrdinals(unittest.TestCase):
    def setUp(self) -> None:
        self._norm = VoiceTranscriptNormalizer()

    def test_irregular_hindi_numbers_and_devanagari_digits(self) -> None:
        samples = (
            ("Volume unnis kar do.", 19),
            ("Volume bees kar do.", 20),
            ("Volume pachees kar do.", 25),
            ("Volume chalis kar do.", 40),
            ("Volume chaalis kar do.", 40),
            ("Volume pachas kar do.", 50),
            ("Volume pachhattar kar do.", 75),
            ("Volume pachaasi kar do.", 85),
            ("Volume ninyanve kar do.", 99),
            ("Volume sau kar do.", 100),
            ("वॉल्यूम ४० कर दो।", 40),
            ("वॉल्यूम पचहत्तर कर दो।", 75),
            ("वॉल्यूम सौ कर दो।", 100),
        )
        for raw, expected in samples:
            res = self._norm.normalize(raw)
            self.assertEqual(res.extracted_slots.get("numeric_value"), expected, msg=f"Failed on {raw}")
            self.assertFalse(res.extracted_slots.get("numeric_ambiguous", False), msg=f"Unexpected ambiguity on {raw}")

    def test_verb_auxiliary_do_never_parsed_as_two(self) -> None:
        res_hi = self._norm.normalize("Jarvis, browser khol do.")
        self.assertNotIn("numeric_value", res_hi.extracted_slots)
        self.assertEqual(res_hi.canonical_command_text, "browser khol do")

        res_deva = self._norm.normalize("नोटपैड खोल दो।")
        self.assertNotIn("numeric_value", res_deva.extracted_slots)
        self.assertEqual(res_deva.canonical_command_text, "notepad khol do")

    def test_relative_vs_absolute_distinction_and_clarification(self) -> None:
        abs_res = self._norm.normalize("Volume 40 kar do.")
        self.assertEqual(abs_res.extracted_slots.get("numeric_value"), 40)
        self.assertNotEqual(abs_res.status, NormalizationStatus.CLARIFICATION_REQUIRED)

        rel_amb = self._norm.normalize("Volume 40 aur badhao.")
        self.assertEqual(rel_amb.status, NormalizationStatus.CLARIFICATION_REQUIRED)
        self.assertEqual(rel_amb.error_code, "TRANSCRIPT_NUMBER_AMBIGUOUS")

        rel_deva = self._norm.normalize("वॉल्यूम 40 और बढ़ाओ।")
        self.assertEqual(rel_deva.status, NormalizationStatus.CLARIFICATION_REQUIRED)
        self.assertEqual(rel_deva.error_code, "TRANSCRIPT_NUMBER_AMBIGUOUS")

    def test_ordinal_domain_vs_ambiguous_reference(self) -> None:
        amb_ord = self._norm.normalize("पहली वाली चलाओ।")
        self.assertEqual(amb_ord.extracted_slots.get("ordinal"), 1)
        self.assertTrue(amb_ord.extracted_slots.get("ordinal_domain_ambiguous"))

        dom_ord = self._norm.normalize("Third tab select karo.")
        self.assertEqual(dom_ord.extracted_slots.get("ordinal"), 3)
        self.assertEqual(dom_ord.extracted_slots.get("ordinal_domain"), "browser_tab")
        self.assertFalse(dom_ord.extracted_slots.get("ordinal_domain_ambiguous"))


if __name__ == "__main__":
    unittest.main()
