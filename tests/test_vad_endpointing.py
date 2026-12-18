"""Unit tests for trailing silence endpointing, pause resets, and post-roll retention."""

from __future__ import annotations

import threading
import time
import unittest
from dataclasses import replace

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat
from jarvis_lite.voice.vad import (
    DetectorState,
    LiveVadMonitor,
    StopReason,
    VadError,
    VoiceActivityService,
)
from tests.fixtures.audio.fixture_builder import (
    build_vad_scenario,
    generate_silence_pcm,
    generate_sine_pcm,
)


class TestVadEndpointing(unittest.TestCase):
    def test_trailing_silence_resets_when_activity_resumes_after_pause(self) -> None:
        cfg = build_config_from_dict(get_default_config_dict())
        svc = VoiceActivityService(cfg)
        scen = build_vad_scenario("paused_speech")
        res = svc.analyze_pcm(scen.pcm_bytes)
        self.assertEqual(res.status, DetectorState.COMPLETED)
        # Must cover both activity bursts and the 350ms internal pause + 200ms post-roll
        self.assertEqual(res.speech_start_sample, scen.expected_speech_start_sample)
        self.assertGreaterEqual(res.speech_end_sample or 0, (scen.expected_speech_end_sample or 0) - 320)
        self.assertAlmostEqual(res.post_roll_retained_ms, 200.0, delta=0.5)

    def test_mode_b_live_endpoint_fires_once_and_rejects_noncanonical_format(self) -> None:
        cfg = build_config_from_dict(get_default_config_dict())
        vv = cfg.voice.vad

        with self.assertRaises(VadError) as ctx:
            LiveVadMonitor(vad_config=vv, native_format=AudioFormat(sample_rate=48000, channels=2))
        self.assertEqual(ctx.exception.error_code, "VAD_LIVE_MODE_UNAVAILABLE")

        stopped_evt = threading.Event()
        stop_calls: list[int] = []

        def _on_stop() -> None:
            stop_calls.append(1)
            stopped_evt.set()

        mon = LiveVadMonitor(
            vad_config=vv,
            native_format=TARGET_CAPTURE_FORMAT,
            auto_endpoint=True,
            on_endpoint_stop=_on_stop,
        )
        try:
            pcm = generate_sine_pcm(duration_seconds=0.35) + generate_silence_pcm(duration_seconds=0.95)
            for idx in range(0, len(pcm), 640):
                mon.enqueue_chunk(pcm[idx : idx + 640])
            self.assertTrue(stopped_evt.wait(timeout=2.0))
            time.sleep(0.05)
            self.assertEqual(len(stop_calls), 1)
        finally:
            mon.close()

    def test_initial_activity_timeout_flagged_only_before_speech_starts(self) -> None:
        cfg = build_config_from_dict(get_default_config_dict())
        short_to = replace(
            cfg,
            voice=replace(cfg.voice, vad=replace(cfg.voice.vad, initial_activity_timeout_ms=1000)),
        )
        svc = VoiceActivityService(short_to)
        long_sil = generate_silence_pcm(duration_seconds=1.5)
        res = svc.analyze_pcm(long_sil)
        self.assertEqual(res.stop_reason, StopReason.INITIAL_ACTIVITY_TIMEOUT)
        self.assertEqual(res.status, DetectorState.NO_ACTIVITY)


if __name__ == "__main__":
    unittest.main()
