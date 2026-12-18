"""Tests for phoneme vocab validation, unknown phoneme rejection, & token limits."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.voice.synthesis.asset_manager import extract_kokoro_vocab
from jarvis_lite.voice.text_normalization.phoneme_processor import phonemize_and_validate_segment


class _FakeBackend:
    def __init__(self, out: str) -> None:
        self._out = out

    def phonemize(self, texts: list[str], strip: bool = True) -> list[str]:
        _ = (texts, strip)
        return [self._out]


class TestPhonemeValidation(unittest.TestCase):
    def test_rejects_unknown_phonemes_and_excessive_tokens_without_silent_drops(self) -> None:
        vocab = {"$": 0, "a": 1, "b": 2, " ": 3, "ɡ": 4, "—": 5}
        # Reviewed lossless glyph maps ASCII g -> IPA ɡ cleanly
        ok_rep = phonemize_and_validate_segment(
            text="test",
            language_tag="en-gb",
            vocab=vocab,
            backend_factory=lambda _lang: _FakeBackend("a g—b"),
        )
        self.assertTrue(ok_rep.valid)
        self.assertEqual(ok_rep.token_ids, (0, 1, 3, 4, 5, 2, 0))

        # Unmapped phoneme raises explicit TTS_UNKNOWN_PHONEME rather than dropping
        bad_rep = phonemize_and_validate_segment(
            text="test",
            language_tag="en-gb",
            vocab=vocab,
            backend_factory=lambda _lang: _FakeBackend("a Z b"),
        )
        self.assertFalse(bad_rep.valid)
        self.assertEqual(bad_rep.error_code, "TTS_UNKNOWN_PHONEME")
        self.assertIn("Z", bad_rep.rejected_symbols)

        # Excessive token count rejected cleanly
        long_rep = phonemize_and_validate_segment(
            text="test",
            language_tag="en-gb",
            vocab=vocab,
            max_context_tokens=510,
            backend_factory=lambda _lang: _FakeBackend("a" * 511),
        )
        self.assertFalse(long_rep.valid)
        self.assertEqual(long_rep.error_code, "TTS_CONTEXT_LIMIT_EXCEEDED")

    def test_real_kokoro_vocab_compatibility_when_assets_present(self) -> None:
        cfg_p = Path("models/tts/kokoro/config.json")
        tok_p = Path("models/tts/kokoro/tokenizer.json")
        if not cfg_p.is_file() or not tok_p.is_file():
            self.skipTest("Kokoro assets not installed locally.")
        vocab, _src, _err = extract_kokoro_vocab(cfg_p, tok_p)
        assert vocab is not None
        en_rep = phonemize_and_validate_segment(text="Google Chrome is ready.", language_tag="en-gb", vocab=vocab)
        self.assertTrue(en_rep.valid)
        self.assertGreater(en_rep.content_token_count, 5)

        hi_rep = phonemize_and_validate_segment(text="नमस्ते सर। क्रोम खुल गया है।", language_tag="hi-in", vocab=vocab)
        self.assertTrue(hi_rep.valid)
        self.assertGreater(hi_rep.content_token_count, 5)
