"""Tests for semantic preservation of negation, quantities, partial execution, & status honesty."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.voice.normalizer import ResponseStatusMetadata, SpeechNormalizer
from jarvis_lite.voice.text_normalization.semantic_validation import validate_semantic_integrity


class TestSpeechSemantics(unittest.TestCase):
    def test_negation_quantities_and_uncertainty_remain_intact(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            norm = SpeechNormalizer(config=snap.config, project_root=Path("."))
            samples = [
                ("Chrome open nahi hua.", "hinglish", "नहीं"),
                ("3 out of 5 files were processed.", "en", "three"),
                ("Volume was already 40 percent.", "en", "already"),
                ("Confirmation required.", "en", "Confirmation required"),
                ("File creation could not be verified.", "en", "could not"),
            ]
            for text, lang, must_have in samples:
                res = norm.normalize(text, language=lang)
                self.assertTrue(res.semantic_preserved)
                self.assertIn(must_have.lower(), res.speech_ready_text.lower())
        finally:
            app.shutdown()

    def test_semantic_validator_catches_negation_loss_or_status_reversal(self) -> None:
        ok_lost_neg, _ = validate_semantic_integrity(
            original_text="Chrome open nahi hua.",
            speech_ready_text="Chrome opened successfully.",
        )
        self.assertFalse(ok_lost_neg)

        ok_flipped, _ = validate_semantic_integrity(
            original_text="Action failed cleanly.",
            speech_ready_text="Action completed.",
            metadata=ResponseStatusMetadata(outcome="FAILED"),
        )
        self.assertFalse(ok_flipped)
