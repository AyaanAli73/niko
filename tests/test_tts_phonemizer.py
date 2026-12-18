"""Tests for English/Hindi phonemization, unknown phoneme rejection, and token bounds."""

from __future__ import annotations

import unittest

from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.synthesis.language_policy import canonicalize_tts_language
from jarvis_lite.voice.synthesis.phonemizer import (
    DualFrontendPhonemizer,
    tokenize_phonemes_to_kokoro_ids,
)


class _StubBackend:
    def __init__(self, out_map: dict[str, str]) -> None:
        self._out = out_map

    def phonemize(self, texts: list[str], strip: bool = True) -> list[str]:
        return [self._out.get(texts[0], "a b")]


class TestTtsPhonemizer(unittest.TestCase):
    def test_vocab_tokenization_and_unknown_phoneme_rejection(self) -> None:
        vocab = {"a": 1, "b": 2, " ": 3, "h": 4}
        ids = tokenize_phonemes_to_kokoro_ids(phonemes="a b", vocab=vocab)
        self.assertEqual(ids, (0, 1, 3, 2, 0))

        with self.assertRaises(TtsError) as ctx_unk:
            tokenize_phonemes_to_kokoro_ids(phonemes="a Z", vocab=vocab)
        self.assertEqual(ctx_unk.exception.error_code, "TTS_UNKNOWN_PHONEME")

        with self.assertRaises(TtsError) as ctx_len:
            tokenize_phonemes_to_kokoro_ids(phonemes="a" * 511, vocab=vocab, max_context_tokens=510)
        self.assertEqual(ctx_len.exception.error_code, "TTS_CONTEXT_LIMIT_EXCEEDED")

    def test_english_vs_hindi_language_separation(self) -> None:
        with self.assertRaises(TtsError) as ctx:
            canonicalize_tts_language("en-gb", "नमस्ते सर।")
        self.assertEqual(ctx.exception.error_code, "TTS_LANGUAGE_UNSUPPORTED")

        self.assertEqual(canonicalize_tts_language("hi", "नमस्ते सर।"), "hi-in")

        seen_langs: list[str] = []

        def factory(es_lang: str) -> _StubBackend:
            seen_langs.append(es_lang)
            return _StubBackend({"Good morning": "a b", "नमस्ते": "h a"})

        phon = DualFrontendPhonemizer(vocab={"a": 1, "b": 2, " ": 3, "h": 4}, backend_factory=factory)
        en_seq = phon.phonemize_and_encode(text="Good morning", language_tag="en-gb")
        hi_seq = phon.phonemize_and_encode(text="नमस्ते", language_tag="hi-in")
        self.assertEqual(en_seq.frontend_name, "espeakng:en-gb")
        self.assertEqual(hi_seq.frontend_name, "espeakng:hi")
        self.assertEqual(seen_langs, ["en-gb", "hi"])
