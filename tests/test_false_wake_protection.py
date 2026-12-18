"""Tests for false-wake prevention metrics, event deduplication, & emergency stop lock."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.evaluation.wakeword_evaluator import evaluate_wakeword_sequences
from jarvis_lite.voice.wakeword.activation_controller import WakeActivationController
from jarvis_lite.voice.wakeword.models import WakewordLifecycleState
from jarvis_lite.voice.wakeword.provider import WAKE_FRAME_BYTES, FakeWakeWordProvider


class TestFalseWakeProtection(unittest.TestCase):
    def test_evaluator_counts_distinct_events_and_computes_frr_and_fah(self) -> None:
        # 2 positive attempts (each triggers on 2 consecutive >= 0.60 frames);
        # 1 negative clip containing an isolated 1-frame spike (0.85, 0.10) -> 0 false wakes!
        pos_clip = b"\x01\x00" * (WAKE_FRAME_BYTES * 4 // 2)  # 4 frames = 320ms
        neg_clip = b"\x02\x00" * (WAKE_FRAME_BYTES * 4 // 2)

        prov = FakeWakeWordProvider(
            scores=[
                # Pos 1: noise, peak, peak, noise
                0.10, 0.72, 0.81, 0.10,
                # Pos 2: noise, peak, peak, noise
                0.15, 0.65, 0.70, 0.05,
                # Neg 1: isolated spike (not 2 consecutive!)
                0.10, 0.85, 0.10, 0.10,
            ]
        )
        prov.initialize()
        metrics = evaluate_wakeword_sequences(
            provider=prov,
            positive_clips=[pos_clip, pos_clip],
            negative_clips=[neg_clip],
            threshold=0.60,
            consecutive_detection_frames=2,
            cooldown_seconds=2.0,
        )
        self.assertEqual(metrics["positive_detected"], 2)
        self.assertEqual(metrics["false_rejections"], 0)
        self.assertEqual(metrics["false_rejection_rate"], 0.0)
        self.assertEqual(metrics["distinct_false_wake_events"], 0)
        self.assertEqual(metrics["false_accepts_per_hour"], 0.0)
        self.assertFalse(metrics["representative_hours_threshold_met"])

    def test_emergency_stop_and_session_lock_refuse_auto_reenable(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            fake = FakeWakeWordProvider(default_score=0.05)
            ctrl = WakeActivationController(config=snap.config, budget_manager=budget, provider=fake)
            ctrl.enable_wake_listening(explicit_user_action=True, qualified=True)

            self.assertEqual(ctrl.emergency_stop(), WakewordLifecycleState.SUSPENDED)
            self.assertFalse(ctrl.mic_stream_active)
            # Non-explicit resume after emergency stop stays suspended!
            self.assertEqual(
                ctrl.resume_wake_listening(explicit_user_action=False),
                WakewordLifecycleState.SUSPENDED,
            )
            # Session lock behaves identically
            ctrl.enable_wake_listening(explicit_user_action=True, qualified=True)
            ctrl.suspend_wake_listening(reason="session_lock")
            self.assertEqual(
                ctrl.resume_wake_listening(explicit_user_action=False),
                WakewordLifecycleState.SUSPENDED,
            )
        finally:
            app.shutdown()
