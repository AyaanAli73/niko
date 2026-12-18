"""Tests for WakeActivationController lifecycle, pre-roll, PTT ownership, playback hooks, & timeouts."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.wakeword.activation_controller import WakeActivationController
from jarvis_lite.voice.wakeword.models import WakewordLifecycleState
from jarvis_lite.voice.wakeword.provider import WAKE_FRAME_BYTES, FakeWakeWordProvider


class TestWakewordLifecycle(unittest.TestCase):
    def test_explicit_opt_in_preroll_immediate_command_and_no_command_timeout(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            fake = FakeWakeWordProvider(scores=[0.1, 0.8, 0.85, 0.05])
            ctrl = WakeActivationController(config=snap.config, budget_manager=budget, provider=fake)

            with self.assertRaises(PermissionError):
                ctrl.enable_wake_listening(explicit_user_action=False)

            st = ctrl.enable_wake_listening(explicit_user_action=True, qualified=True)
            self.assertEqual(st, WakewordLifecycleState.ARMED)
            self.assertTrue(ctrl.is_listening_indicator_visible)

            frame_a = b"\x11\x00" * (WAKE_FRAME_BYTES // 2)
            frame_b = b"\x22\x00" * (WAKE_FRAME_BYTES // 2)
            self.assertIsNone(ctrl.feed_audio_chunk(frame_a, now_monotonic=10.0))
            self.assertIsNone(ctrl.feed_audio_chunk(frame_a, now_monotonic=10.08))
            trig = ctrl.feed_audio_chunk(frame_b, now_monotonic=10.16)
            self.assertIsNotNone(trig)
            assert trig is not None
            self.assertTrue(trig.accepted)
            self.assertEqual(trig.state, WakewordLifecycleState.WAKE_DETECTED)
            # Rolling pre-roll preserved initial frames cleanly
            self.assertEqual(len(trig.command_pcm_bytes), 3 * WAKE_FRAME_BYTES)

            # Stale generation capture rejected safely
            stale = ctrl.capture_command_after_wake(
                expected_generation=trig.request_generation - 1,
                trailing_command_chunks=[frame_b],
                has_speech_after_wake=True,
            )
            self.assertFalse(stale.accepted)
            self.assertEqual(stale.error_code, "WAKE_STALE_GENERATION")

            # Valid no-command timeout transitions safely back to ARMED without STT invocation
            timed_out = ctrl.capture_command_after_wake(
                expected_generation=trig.request_generation,
                trailing_command_chunks=[],
                has_speech_after_wake=False,
            )
            self.assertFalse(timed_out.accepted)
            self.assertTrue(timed_out.timed_out_no_command)
            self.assertEqual(ctrl.state, WakewordLifecycleState.ARMED)
        finally:
            app.shutdown()

    def test_ptt_handoff_and_playback_suspension_reset_and_resume(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            fake = FakeWakeWordProvider(default_score=0.05)
            ctrl = WakeActivationController(config=snap.config, budget_manager=budget, provider=fake)
            ctrl.enable_wake_listening(explicit_user_action=True, qualified=True)

            # Manual PTT takes ownership by suspending wake
            self.assertEqual(ctrl.on_manual_ptt_start(), WakewordLifecycleState.SUSPENDED)
            self.assertFalse(ctrl.mic_stream_active)
            # Completes and returns cleanly when policy permits
            self.assertEqual(ctrl.on_manual_ptt_complete(), WakewordLifecycleState.ARMED)

            # Assistant TTS playback hook suspends & resumes with cooldown
            self.assertEqual(
                ctrl.suspend_wake_listening(reason="assistant_playback"),
                WakewordLifecycleState.SUSPENDED,
            )
            self.assertEqual(ctrl.resume_wake_listening(), WakewordLifecycleState.ARMED)
            ctrl.disable_wake_listening()
            self.assertFalse(ctrl.mic_stream_active)
        finally:
            app.shutdown()
