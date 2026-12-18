"""Tests for search query, personal name, filename, URL, and spoken symbol literal protection."""

from __future__ import annotations

import unittest

from jarvis_lite.voice.normalization.models import NormalizationStatus
from jarvis_lite.voice.transcript_normalizer import VoiceTranscriptNormalizer


class TestVoiceLiteralPreservation(unittest.TestCase):
    def setUp(self) -> None:
        self._norm = VoiceTranscriptNormalizer()

    def test_preserves_search_queries_with_embedded_command_words_and_names(self) -> None:
        r_bl = self._norm.normalize("यूट्यूब पर Blender animation tutorial सर्च करो।")
        self.assertEqual(r_bl.extracted_slots.get("query"), "Blender animation tutorial")
        self.assertNotIn("application_alias", r_bl.extracted_slots)

        r_q = self._norm.normalize('Search Google for "how to close Chrome".')
        self.assertEqual(r_q.extracted_slots.get("query"), "how to close Chrome")
        self.assertFalse(any(t.intent_token == "CLOSE_CANDIDATE" for t in r_q.normalized_tokens))

        r_j = self._norm.normalize("YouTube par Jarvis AI tutorial search karo.")
        self.assertFalse(r_j.is_assistant_addressed)
        self.assertEqual(r_j.extracted_slots.get("query"), "Jarvis AI tutorial")

        r_nm = self._norm.normalize("Google par Ayan Sharma portfolio search karo.")
        self.assertEqual(r_nm.extracted_slots.get("query"), "Ayan Sharma portfolio")

    def test_spoken_cpp_offers_candidate_without_silent_rewrite(self) -> None:
        res = self._norm.normalize("Search YouTube for C plus plus tutorials.")
        self.assertEqual(res.extracted_slots.get("query"), "C plus plus tutorials")
        self.assertIn("C++ tutorials", res.literal_spans[0].spelling_candidates)
        self.assertEqual(res.status, NormalizationStatus.CLARIFICATION_REQUIRED)
        self.assertEqual(res.error_code, "TRANSCRIPT_LITERAL_AMBIGUOUS")

    def test_preserves_filenames_and_urls_verbatim(self) -> None:
        res = self._norm.normalize("Find resume.pdf in Downloads.")
        self.assertEqual(res.extracted_slots.get("filename"), "resume.pdf")
        self.assertEqual(res.extracted_slots.get("root"), "downloads")

        res_url = self._norm.normalize("Search Google for https://example.com setup guide.")
        self.assertEqual(res_url.extracted_slots.get("query"), "https://example.com setup guide")


if __name__ == "__main__":
    unittest.main()
