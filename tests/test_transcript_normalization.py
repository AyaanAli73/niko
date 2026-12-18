"""Tests for Part 6.4 multilingual transcript normalization, Unicode safety, and optional display modes."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from jarvis_lite.voice.normalization.models import DisplayMode, NormalizationStatus
from jarvis_lite.voice.transcript_normalizer import VoiceTranscriptNormalizer


class TestTranscriptNormalization(unittest.TestCase):
    def setUp(self) -> None:
        self._norm = VoiceTranscriptNormalizer()

    def test_english_devanagari_hinglish_and_raw_immutability(self) -> None:
        cases = (
            ("Open Chrome.", "latin", "open chrome"),
            ("Jarvis, browser khol do.", "latin", "browser"),
            ("जार्विस, क्रोम खोलो।", "devanagari", "chrome"),
            ("यूट्यूब पर Blender animation tutorial सर्च करो।", "mixed", "Blender animation tutorial"),
        )
        for raw, expected_script, expected_substr in cases:
            res = self._norm.normalize(raw)
            self.assertEqual(res.raw_text, raw)
            self.assertEqual(res.script_profile, expected_script)
            self.assertIn(expected_substr.lower(), res.canonical_command_text.lower())
            self.assertTrue(res.review_required)

    def test_devanagari_combining_marks_and_unicode_spans_preserved(self) -> None:
        raw = "कृपया नोटपैड खोलो।"
        res = self._norm.normalize(raw)
        self.assertEqual(res.raw_text, raw)
        self.assertEqual(res.assistant_prefix, None)
        self.assertEqual(res.canonical_command_text, "notepad kholo")
        self.assertTrue(any(t.intent_token == "OPEN" for t in res.normalized_tokens))

    def test_optional_roman_hindi_and_bilingual_display_keep_names_intact(self) -> None:
        raw = "यूट्यूब पर अयान शर्मा सर्च करो।"
        r_orig = self._norm.normalize(raw, display_mode=DisplayMode.ORIGINAL)
        self.assertEqual(r_orig.display_text, raw)

        r_rom = self._norm.normalize(raw, display_mode=DisplayMode.ROMAN_HINDI)
        self.assertIn("YouTube", r_rom.display_text)
        # Unknown personal name stays untouched in Devanagari (no fake machine translation)
        self.assertIn("अयान शर्मा", r_rom.display_text)

        r_bi = self._norm.normalize(raw, display_mode=DisplayMode.BILINGUAL)
        self.assertIn(raw, r_bi.display_text)
        self.assertIn("Roman Hindi:", r_bi.display_text)

    def test_rejects_control_chars_and_unsupported_hallucinated_scripts(self) -> None:
        bad_ctl = self._norm.normalize("open\x00chrome")
        self.assertEqual(bad_ctl.status, NormalizationStatus.INVALID_TRANSCRIPT)
        self.assertEqual(bad_ctl.error_code, "TRANSCRIPT_INVALID")

        bad_script = self._norm.normalize("안녕하세요")
        self.assertEqual(bad_script.status, NormalizationStatus.INVALID_TRANSCRIPT)
        self.assertEqual(bad_script.error_code, "TRANSCRIPT_UNSUPPORTED_SCRIPT")

    def test_corpora_coverage_minimums(self) -> None:
        norm_lines = [
            json.loads(line)
            for line in Path("tests/fixtures/transcripts/normalization_cases.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        clar_lines = [
            json.loads(line)
            for line in Path("tests/fixtures/transcripts/clarification_cases.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.assertGreaterEqual(len(norm_lines), 150)
        self.assertGreaterEqual(sum(1 for c in norm_lines if "expected_numeric_value" in c), 40)
        self.assertGreaterEqual(sum(1 for c in norm_lines if c.get("expected_negated") or "expected_literal" in c), 30)
        self.assertGreaterEqual(len(clar_lines), 30)


if __name__ == "__main__":
    unittest.main()
