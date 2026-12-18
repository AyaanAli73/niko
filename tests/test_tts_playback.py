"""Tests for half-duplex SpeakerController playback, wake-word suspension, & mic safety."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.speaker import SpeakerController, enumerate_output_devices
from jarvis_lite.voice.synthesis.waveform_validation import validate_and_pack_waveform
from jarvis_lite.voice.wakeword import (
    FakeWakeWordProvider,
    WakeActivationController,
    WakewordLifecycleState,
)


class _DummyCaptureMgr:
    def __init__(self, recording: bool) -> None:
        self.is_recording = recording


class TestTtsPlayback(unittest.TestCase):
    def test_enumerate_output_devices_runs_silently(self) -> None:
        devs = enumerate_output_devices()
        self.assertIsInstance(devs, list)

    def test_playback_suspends_and_resumes_wake_and_refuses_active_mic(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize(runtime_overrides={"voice": {"tts": {"enabled": True, "playback": {"post_playback_cooldown_ms": 50}}}})
        try:
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            fake_wake = FakeWakeWordProvider(default_score=0.05)
            wake_ctrl = WakeActivationController(config=snap.config, budget_manager=budget, provider=fake_wake)
            wake_ctrl.enable_wake_listening(explicit_user_action=True, qualified=True)
            self.assertEqual(wake_ctrl.state, WakewordLifecycleState.ARMED)

            observed_states_during_play: list[WakewordLifecycleState] = []

            def fake_backend(_wf, *, cancel_event=None, cancel_token=None) -> str:
                observed_states_during_play.append(wake_ctrl.state)
                return "completed"

            spk = SpeakerController(
                config=snap.config,
                wake_controller=wake_ctrl,
                capture_manager=_DummyCaptureMgr(False),
                playback_backend=fake_backend,
            )
            wf = validate_and_pack_waveform([0.05] * 2400)
            st, _dur = spk.play_waveform(wf)
            self.assertEqual(st, "completed")
            self.assertEqual(observed_states_during_play, [WakewordLifecycleState.SUSPENDED])
            self.assertEqual(wake_ctrl.state, WakewordLifecycleState.ARMED)

            # Active recording prevents simultaneous playback cleanly
            spk_busy = SpeakerController(
                config=snap.config,
                capture_manager=_DummyCaptureMgr(True),
                playback_backend=fake_backend,
            )
            with self.assertRaises(Exception):
                spk_busy.play_waveform(wf)
        finally:
            app.shutdown()

    def test_playback_does_not_auto_resume_wake_after_emergency_stop(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize(runtime_overrides={"voice": {"tts": {"enabled": True, "playback": {"post_playback_cooldown_ms": 50}}}})
        try:
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            fake_wake = FakeWakeWordProvider(default_score=0.05)
            wake_ctrl = WakeActivationController(config=snap.config, budget_manager=budget, provider=fake_wake)
            wake_ctrl.enable_wake_listening(explicit_user_action=True, qualified=True)

            def trigger_stop_during_play(_wf, *, cancel_event=None, cancel_token=None) -> str:
                wake_ctrl.emergency_stop()
                return "cancelled"

            spk = SpeakerController(
                config=snap.config,
                wake_controller=wake_ctrl,
                playback_backend=trigger_stop_during_play,
            )
            wf = validate_and_pack_waveform([0.05] * 2400)
            st, _ = spk.play_waveform(wf)
            self.assertEqual(st, "cancelled")
            # Emergency stop lock must keep wake listening SUSPENDED even after playback finishes
            self.assertEqual(wake_ctrl.state, WakewordLifecycleState.SUSPENDED)
        finally:
            app.shutdown()
