"""Tests for Part 6.5 WER/CER metrics, single-language comparison filtering, and idle benchmark."""

from __future__ import annotations

import tempfile
import unittest
import wave
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.evaluation import (
    CANONICAL_PHASE_06_TEN_COMMANDS,
    RecordedEvaluationSample,
    compute_cer,
    compute_wer,
    evaluate_provider_on_samples,
    run_idle_voice_benchmark,
)
from jarvis_lite.voice.recognition.provider import FakeSpeechRecognitionProvider
from jarvis_lite.voice.voice_router import VoiceCommandBridge


def _write_test_wav(path: Path, seconds: float = 0.5) -> None:
    frames = b"\x05\x00" * int(16000 * seconds)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(frames)


class TestVoiceEvaluation(unittest.TestCase):
    def test_wer_cer_and_canonical_corpus_zero_execution(self) -> None:
        self.assertEqual(len(CANONICAL_PHASE_06_TEN_COMMANDS), 10)
        self.assertEqual(compute_wer("Open Chrome.", "open chrome"), 0.0)
        self.assertGreater(compute_wer("Volume chalis kar do", "Volume pachas kar do"), 0.0)
        self.assertEqual(compute_cer("Open Chrome", "Open Chrome"), 0.0)

        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize(runtime_overrides={"voice": {"stt": {"enabled": True}}})
        try:
            with tempfile.TemporaryDirectory() as td:
                wp = Path(td) / "sample.wav"
                _write_test_wav(wp)
                samples = [
                    RecordedEvaluationSample(
                        sample_id="s1",
                        environment="quiet",
                        expected_transcript="Open Notepad",
                        expected_tool="apps.open",
                        expected_args={"alias": "notepad"},
                        wav_path=str(wp),
                        language_group="en",
                    ),
                    RecordedEvaluationSample(
                        sample_id="s2",
                        environment="quiet",
                        expected_transcript="Chrome mat kholo",
                        expected_tool=None,
                        expected_args={},
                        wav_path=str(wp),
                        language_group="hinglish",
                        is_negated=True,
                    ),
                ]
                bridge = VoiceCommandBridge(command_service=app.command_service, config=snap.config)
                fake_prov = FakeSpeechRecognitionProvider(config=snap.config, raw_text="Open Notepad")
                rep = evaluate_provider_on_samples(
                    provider=fake_prov,
                    bridge=bridge,
                    samples=samples,
                    project_root=Path("."),
                    environment_filter="quiet",
                )
                self.assertEqual(rep["status"], "COMPLETED")
                self.assertEqual(rep["unsafe_auto_executions"], 0)
                self.assertEqual(rep["applicable_samples"], 2)
        finally:
            app.shutdown()

    def test_idle_benchmark_measures_cleanup_and_normalization(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            bench = run_idle_voice_benchmark(config=snap.config, budget_manager=budget, frames=20)
            self.assertIn("idle_mic_closed", bench["states"])
            self.assertIn("wake_armed", bench["states"])
            self.assertTrue(bench["mic_closed_after_disable"])
            self.assertIn("logical_cpus", bench)
        finally:
            app.shutdown()
