"""Tests for ApplicationRegistry-backed Devanagari/Hinglish aliases and fuzzy execution blocks."""

from __future__ import annotations

import unittest

from jarvis_lite.voice.normalization.models import NormalizationStatus
from jarvis_lite.voice.transcript_normalizer import VoiceTranscriptNormalizer


class TestHinglishAliases(unittest.TestCase):
    def setUp(self) -> None:
        self._norm = VoiceTranscriptNormalizer(preferred_browser="google_chrome")

    def test_resolves_reviewed_app_and_service_aliases(self) -> None:
        expected_apps = (
            ("क्रोम खोलो।", "google_chrome", True),
            ("गूगल क्रोम खोलो।", "google_chrome", True),
            ("वीएस कोड खोलो।", "vscode", True),
            ("नोटपैड खोल दो।", "notepad", True),
            ("कैलकुलेटर खोलो।", "calculator", True),
            ("एज खोलो।", "microsoft_edge", True),
            ("फाइल एक्सप्लोरर खोलो।", "file_explorer", True),
            ("Jarvis, browser khol do.", "google_chrome", True),
            ("ब्लेंडर खोलो।", "blender", False),
        )
        for text, canon_id, is_reg in expected_apps:
            res = self._norm.normalize(text)
            self.assertEqual(res.extracted_slots.get("application_alias"), canon_id, msg=text)
            self.assertEqual(res.extracted_slots.get("application_registered"), is_reg, msg=text)

        yt = self._norm.normalize("YouTube par Python search karo.")
        self.assertEqual(yt.extracted_slots.get("service"), "youtube")
        self.assertNotIn("application_alias", yt.extracted_slots)

    def test_fuzzy_close_match_only_suggests_and_requests_clarification(self) -> None:
        res = self._norm.normalize("Open Chrom.")
        self.assertEqual(res.status, NormalizationStatus.CLARIFICATION_REQUIRED)
        self.assertEqual(res.error_code, "TRANSCRIPT_ALIAS_AMBIGUOUS")
        self.assertNotIn("application_alias", res.extracted_slots)
        self.assertTrue(res.extracted_slots.get("fuzzy_application_candidates"))


if __name__ == "__main__":
    unittest.main()
