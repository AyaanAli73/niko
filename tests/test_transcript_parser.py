"""Tests for strict UTF-8 whisper.cpp JSON parsing, timestamps, and security boundaries."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.transcript_parser import parse_whisper_json_output


class TestTranscriptParser(unittest.TestCase):
    def test_parses_multilingual_hindi_english_utf8_verbatim(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            t0 = time.time() - 0.1
            out = d / "out.json"
            out.write_text(
                json.dumps(
                    {
                        "result": {"language": "hi"},
                        "transcription": [
                            {"offsets": {"from": 0, "to": 900}, "text": " नोटपैड ", "no_speech_prob": 0.04, "avg_logprob": -0.2},
                            {"offsets": {"from": 900, "to": 1650}, "text": "open करो", "no_speech_prob": 0.08, "avg_logprob": -0.3},
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            parsed = parse_whisper_json_output(out, expected_dir=d, launch_wall_time=t0, utterance_offset_ms=300)
            self.assertEqual(parsed.detected_language, "hi")
            self.assertEqual(parsed.raw_text, "नोटपैड open करो")
            self.assertTrue(parsed.confidence_available)
            self.assertEqual(parsed.segments[0].capture_offset_start_ms, 300)
            self.assertEqual(parsed.segments[1].capture_offset_end_ms, 1950)

    def test_rejects_invalid_utf8_and_stale_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            bad = d / "bad.json"
            bad.write_bytes(b"\xff\xfe{\"transcription\": []}")
            with self.assertRaises(SttError) as ctx:
                parse_whisper_json_output(bad, expected_dir=d, launch_wall_time=time.time() - 1.0)
            self.assertEqual(ctx.exception.code, "STT_OUTPUT_INVALID")

            stale = d / "stale.json"
            stale.write_text('{"transcription": []}', encoding="utf-8")
            old_ts = time.time() - 60.0
            os.utime(stale, (old_ts, old_ts))
            with self.assertRaises(SttError) as ctx_stale:
                parse_whisper_json_output(stale, expected_dir=d, launch_wall_time=time.time())
            self.assertEqual(ctx_stale.exception.code, "STT_OUTPUT_STALE")

    def test_honestly_reports_unavailable_confidence_when_omitted(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            out = d / "plain.json"
            out.write_text(
                json.dumps(
                    {
                        "result": {"language": "en"},
                        "transcription": [{"offsets": {"from": 0, "to": 800}, "text": "open notepad"}],
                    }
                ),
                encoding="utf-8",
            )
            parsed = parse_whisper_json_output(out, expected_dir=d, launch_wall_time=time.time() - 1.0)
            self.assertFalse(parsed.confidence_available)
            self.assertIsNone(parsed.mean_no_speech_prob)
            self.assertIsNone(parsed.mean_logprob)


if __name__ == "__main__":
    unittest.main()
