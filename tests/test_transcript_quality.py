"""Tests for Whisper recognition quality flags, silence hallucinations, and corpus fidelity."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from jarvis_lite.voice.recognition.models import RecognitionMetrics, TranscriptStatus
from jarvis_lite.voice.recognition.transcript_quality import evaluate_transcript_quality


class TestTranscriptQuality(unittest.TestCase):
    def test_flags_empty_silence_markers_and_loops(self) -> None:
        m_ok = RecognitionMetrics(confidence_available=True, mean_no_speech_prob=0.1, mean_logprob=-0.2)

        q_empty = evaluate_transcript_quality(
            raw_text="   ",
            requested_language="auto",
            detected_language="en",
            metrics=m_ok,
            vad_quality_flags=(),
            vad_uncertain=False,
        )
        self.assertEqual(q_empty.status, TranscriptStatus.EMPTY_TRANSCRIPT)
        self.assertTrue(q_empty.review_required)

        for marker in ("[BLANK_AUDIO]", "(music)", "[SILENCE]"):
            q_sil = evaluate_transcript_quality(
                raw_text=marker,
                requested_language="auto",
                detected_language="en",
                metrics=m_ok,
                vad_quality_flags=(),
                vad_uncertain=False,
            )
            self.assertEqual(q_sil.status, TranscriptStatus.NO_SPEECH)
            self.assertIn("SILENCE_MARKER_GENERATED", q_sil.flags)

        q_loop = evaluate_transcript_quality(
            raw_text="thank you thank you thank you thank you",
            requested_language="auto",
            detected_language="en",
            metrics=m_ok,
            vad_quality_flags=(),
            vad_uncertain=False,
        )
        self.assertEqual(q_loop.status, TranscriptStatus.TRANSCRIBED_REVIEW_REQUIRED)
        self.assertIn("REPEATED_PHRASE_LOOP", q_loop.flags)

    def test_requires_review_when_confidence_missing_or_vad_uncertain(self) -> None:
        q_noconf = evaluate_transcript_quality(
            raw_text="open notepad",
            requested_language="en",
            detected_language="en",
            metrics=RecognitionMetrics(confidence_available=False),
            vad_quality_flags=(),
            vad_uncertain=False,
        )
        self.assertEqual(q_noconf.status, TranscriptStatus.TRANSCRIBED_REVIEW_REQUIRED)
        self.assertIn("CONFIDENCE_METADATA_UNAVAILABLE", q_noconf.flags)
        self.assertTrue(q_noconf.review_required)

    def test_bilingual_corpus_critical_tokens_preserved_verbatim(self) -> None:
        corpus_path = Path("tests/fixtures/transcripts/corpus.jsonl")
        records = [json.loads(line) for line in corpus_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertGreaterEqual(len(records), 10)
        m_ok = RecognitionMetrics(confidence_available=True, mean_no_speech_prob=0.05, mean_logprob=-0.2)
        for rec in records:
            q = evaluate_transcript_quality(
                raw_text=rec["expected_text"],
                requested_language=rec["language"],
                detected_language="en" if rec["language"] == "en" else "hi",
                metrics=m_ok,
                vad_quality_flags=(),
                vad_uncertain=False,
            )
            if rec.get("expected_status") == "NO_SPEECH":
                self.assertEqual(q.status, TranscriptStatus.NO_SPEECH)
            else:
                self.assertEqual(q.status, TranscriptStatus.TRANSCRIBED)
                for tok in rec["critical_tokens"]:
                    self.assertIn(tok, rec["expected_text"])


if __name__ == "__main__":
    unittest.main()
