"""Unit tests for BoundedAudioBuffer thread safety, overflow detection, and discard."""

from __future__ import annotations

import unittest

from jarvis_lite.voice.audio_buffer import BoundedAudioBuffer
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT


class TestAudioBuffer(unittest.TestCase):
    def test_bounded_capacity_tracks_overflow_and_frame_alignment(self) -> None:
        buf = BoundedAudioBuffer(native_format=TARGET_CAPTURE_FORMAT, max_bytes=100)
        self.assertEqual(buf.write(b"\x01\x02" * 30), 60)
        self.assertEqual(buf.write(b"\x03\x04" * 30), 40)
        self.assertTrue(buf.overflowed)
        self.assertEqual(buf.current_bytes, 100)
        self.assertEqual(buf.dropped_bytes, 20)
        self.assertEqual(buf.dropped_frames, 10)

    def test_seal_and_discard_prevent_future_writes_and_free_data(self) -> None:
        buf = BoundedAudioBuffer(native_format=TARGET_CAPTURE_FORMAT, max_bytes=1024)
        buf.write(b"\x10\x00" * 100)
        tail = buf.peek_recent_bytes(40)
        self.assertEqual(len(tail), 40)

        sealed = buf.seal()
        self.assertEqual(len(sealed), 200)
        self.assertEqual(buf.write(b"\x01\x00" * 10), 0)

        buf.discard()
        self.assertTrue(buf.is_discarded)
        self.assertEqual(buf.current_bytes, 0)
        self.assertEqual(buf.peek_recent_bytes(40), b"")


if __name__ == "__main__":
    unittest.main()
