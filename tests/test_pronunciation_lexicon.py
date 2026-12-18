"""Tests for brand & technical lexicon, token/case boundaries, ApplicationRegistry reuse, & override safety."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.text_normalization.pronunciation_lexicon import load_pronunciation_lexicons


class TestPronunciationLexicon(unittest.TestCase):
    def test_brands_technical_terms_and_case_boundary_ram_vs_ram(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            loaded = load_pronunciation_lexicons(config=snap.config.voice.tts.pronunciation, project_root=Path("."))
            self.assertEqual(loaded.validation_errors, ())
            self.assertIn("Google Chrome", loaded.app_registry_brands)

            from jarvis_lite.voice.normalizer import SpeechNormalizer

            norm = SpeechNormalizer(config=snap.config, project_root=Path("."))
            # Personal name 'Ram' must remain 'Ram' while acronym 'RAM' becomes 'ram'
            out_ram = norm.normalize("Ram checked 8 GB RAM.", language="en").speech_ready_text
            self.assertTrue(out_ram.startswith("Ram checked"))
            self.assertIn("eight gigabytes ram", out_ram)

            # Punctuation-sensitive tech terms C++, C#, .NET
            out_tech = norm.normalize("Using C++, C#, and .NET.", language="en").speech_ready_text
            self.assertIn("C plus plus", out_tech)
            self.assertIn("C sharp", out_tech)
            self.assertIn("dot net", out_tech)
        finally:
            app.shutdown()

    def test_invalid_user_override_rejected_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "user_overrides.json"
            bad.write_text(
                json.dumps({"revision": "bad", "entries": [{"term": "bad", "language": "en", "spoken_text": "<speak>hack</speak>"}]}),
                encoding="utf-8",
            )
            app = JarvisApplication(project_root=Path("."))
            snap = app.initialize(
                runtime_overrides={
                    "voice": {
                        "tts": {
                            "pronunciation": {
                                "user_overrides_enabled": True,
                                "user_overrides_path": str(bad),
                            }
                        }
                    }
                }
            )
            try:
                with self.assertRaises(TtsError):
                    load_pronunciation_lexicons(
                        config=snap.config.voice.tts.pronunciation,
                        project_root=Path("."),
                        fail_on_invalid_overrides=True,
                    )
            finally:
                app.shutdown()
