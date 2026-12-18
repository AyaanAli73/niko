"""Tests for reviewed VoicePreset registry and voice-language matching."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.synthesis.voice_registry import VoicePresetRegistry


class TestVoicePresets(unittest.TestCase):
    def test_presets_resolve_and_enforce_language_boundaries(self) -> None:
        reg = VoicePresetRegistry(presets_path=Path("config/voice_presets.json"))
        en = reg.resolve_for_request(language="en-gb")
        hi = reg.resolve_for_request(language="hi-in")
        self.assertEqual(en.voice_id, "bm_george")
        self.assertEqual(hi.voice_id, "hm_omega")

        with self.assertRaises(TtsError) as ctx:
            reg.resolve_for_request(language="hi-in", voice_id="bm_george")
        self.assertEqual(ctx.exception.error_code, "TTS_VOICE_MISMATCH")

        with self.assertRaises(TtsError) as ctx_unknown:
            reg.resolve_for_request(language="en-gb", preset_id="fake_clone_voice")
        self.assertEqual(ctx_unknown.exception.error_code, "TTS_VOICE_MISMATCH")
