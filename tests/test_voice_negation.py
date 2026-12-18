"""Tests for Part 6.4 negation preservation outside vs inside literal payloads and compound rejection."""

from __future__ import annotations

import unittest

from jarvis_lite.voice.normalization.models import NormalizationStatus
from jarvis_lite.voice.transcript_normalizer import VoiceTranscriptNormalizer


class TestVoiceNegation(unittest.TestCase):
    def setUp(self) -> None:
        self._norm = VoiceTranscriptNormalizer()

    def test_spoken_negations_across_scripts_suppressed(self) -> None:
        for phrase in (
            "Do not open Chrome.",
            "Don't open Chrome.",
            "Chrome mat kholo.",
            "Chrome nahi kholna.",
            "क्रोम मत खोलो।",
            "क्रोम नहीं खोलना।",
            "Rehne do.",
            "रहने दो।",
        ):
            res = self._norm.normalize(phrase)
            self.assertTrue(res.is_negated, msg=f"Failed detecting negation in: {phrase}")
            self.assertEqual(res.error_code, "TRANSCRIPT_NEGATION_DETECTED")

    def test_negation_inside_quoted_or_typing_literal_preserved_not_command_negated(self) -> None:
        res_q = self._norm.normalize('Notepad mein "Chrome mat kholo" likho.')
        self.assertFalse(res_q.is_negated)
        self.assertEqual(res_q.literal_spans[0].protected_value, "Chrome mat kholo")

        res_unq = self._norm.normalize("Notepad mein Chrome mat kholo likho.")
        self.assertFalse(res_unq.is_negated)
        self.assertEqual(res_unq.extracted_slots.get("text"), "Chrome mat kholo")
        self.assertTrue(res_unq.literal_spans[0].review_required)

    def test_compound_commands_rejected_cleanly(self) -> None:
        res = self._norm.normalize("Open Chrome and close Notepad.")
        self.assertTrue(res.is_compound)
        self.assertEqual(res.status, NormalizationStatus.UNSUPPORTED)
        self.assertEqual(res.error_code, "COMPOUND_COMMAND_UNSUPPORTED")


if __name__ == "__main__":
    unittest.main()
