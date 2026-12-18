"""Tests for 80ms frame assembly, wake-word threshold, hysteresis, debounce, and cooldown."""

from __future__ import annotations

import unittest

from jarvis_lite.voice.wakeword.detector import WakeDebounceDetector
from jarvis_lite.voice.wakeword.provider import (
    WAKE_FRAME_BYTES,
    FakeWakeWordProvider,
    WakeFrameAssembler,
)


class TestWakewordDetector(unittest.TestCase):
    def test_frame_assembler_handles_arbitrary_portaudio_chunk_sizes(self) -> None:
        asm = WakeFrameAssembler(frame_bytes=WAKE_FRAME_BYTES)
        # Push 1000-byte chunks (not aligned to 2560) and verify exact framing without sample loss
        frames = []
        for idx in range(6):
            frames.extend(asm.push(bytes([idx % 250]) * 1000))
        self.assertEqual(len(frames), 2)  # 6000 // 2560 == 2
        self.assertTrue(all(len(f) == WAKE_FRAME_BYTES for f in frames))

    def test_debounce_hysteresis_and_cooldown_prevent_duplicate_triggers(self) -> None:
        det = WakeDebounceDetector(
            threshold=0.60,
            consecutive_detection_frames=2,
            cooldown_seconds=2.0,
        )
        # Single isolated frame spike -> POSSIBLE only, never DETECTED
        p1 = det.observe_score(0.75, now_monotonic=10.0)
        self.assertEqual(p1.detection_status, "POSSIBLE")
        p2 = det.observe_score(0.20, now_monotonic=10.08)
        self.assertEqual(p2.detection_status, "BELOW_THRESHOLD")

        # Sustained 2-frame detection triggers once, then hysteresis + cooldown suppress tail frames
        p3 = det.observe_score(0.70, now_monotonic=11.0)
        self.assertEqual(p3.detection_status, "POSSIBLE")
        p4 = det.observe_score(0.72, now_monotonic=11.08)
        self.assertEqual(p4.detection_status, "DETECTED")
        self.assertFalse(p4.speaker_identity_verified)

        # Continuing high score inside cooldown/hysteresis stays COOLDOWN_SUPPRESSED
        p5 = det.observe_score(0.80, now_monotonic=11.16)
        self.assertEqual(p5.detection_status, "COOLDOWN_SUPPRESSED")
        p6 = det.observe_score(0.80, now_monotonic=12.0)
        self.assertEqual(p6.detection_status, "COOLDOWN_SUPPRESSED")

        # Drop below hysteresis release after cooldown expires -> can detect again cleanly
        det.observe_score(0.10, now_monotonic=13.5)
        self.assertEqual(det.observe_score(0.80, now_monotonic=13.58).detection_status, "POSSIBLE")
        self.assertEqual(det.observe_score(0.82, now_monotonic=13.66).detection_status, "DETECTED")

    def test_fake_provider_rejects_non_80ms_frame_length(self) -> None:
        fp = FakeWakeWordProvider(default_score=0.5)
        fp.initialize()
        with self.assertRaises(ValueError):
            fp.process_audio_frame(b"\x00" * 320)
