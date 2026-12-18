"""Unit tests for fixed-duration FrameSplitter and sample-index preservation."""

from __future__ import annotations

import unittest

from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat
from jarvis_lite.voice.vad import FrameSplitter, VadError
from tests.fixtures.audio.fixture_builder import generate_sine_pcm


class TestAudioFrames(unittest.TestCase):
    def test_splits_exact_20ms_frames_without_losing_or_duplicating_samples(self) -> None:
        pcm = generate_sine_pcm(sample_rate=16000, duration_seconds=0.5)
        splitter = FrameSplitter(audio_format=TARGET_CAPTURE_FORMAT, frame_duration_ms=20)
        # Feed irregular callback block sizes
        slices = (pcm[:110], pcm[110:700], pcm[700:2500], pcm[2500:7990], pcm[7990:])
        emitted = []
        for s in slices:
            emitted.extend(splitter.feed(s))
        tail = splitter.flush_partial()
        self.assertIsNone(tail)
        self.assertEqual(len(emitted), 25)
        self.assertEqual(emitted[0].start_sample, 0)
        self.assertEqual(emitted[-1].end_sample, 8000)
        reconstructed = b"".join(f.pcm_payload for f in emitted)
        self.assertEqual(reconstructed, pcm)

    def test_handles_final_partial_frame_without_inventing_padding_bytes(self) -> None:
        pcm = generate_sine_pcm(sample_rate=16000, duration_seconds=0.253)  # 4048 samples -> 12 full + 208 tail
        splitter = FrameSplitter(audio_format=TARGET_CAPTURE_FORMAT, frame_duration_ms=20)
        full = splitter.feed(pcm)
        tail = splitter.flush_partial()
        self.assertEqual(len(full), 12)
        self.assertIsNotNone(tail)
        assert tail is not None
        self.assertTrue(tail.is_partial)
        self.assertEqual(tail.sample_count, 208)
        self.assertEqual(len(tail.pcm_payload), 416)
        self.assertEqual(b"".join(f.pcm_payload for f in full) + tail.pcm_payload, pcm)

    def test_rejects_malformed_odd_bytes_and_noncanonical_format(self) -> None:
        with self.assertRaises(VadError) as ctx_fmt:
            FrameSplitter(audio_format=AudioFormat(sample_rate=48000, channels=2))
        self.assertEqual(ctx_fmt.exception.error_code, "VAD_FORMAT_UNSUPPORTED")

        splitter = FrameSplitter(audio_format=TARGET_CAPTURE_FORMAT)
        with self.assertRaises(VadError) as ctx_bad:
            splitter.feed(b"\x01\x02\x03")
        self.assertEqual(ctx_bad.exception.error_code, "VAD_FRAME_INVALID")


if __name__ == "__main__":
    unittest.main()
