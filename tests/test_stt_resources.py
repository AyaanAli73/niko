"""Tests for one-heavy-worker coordination between Whisper STT and Qwen local LLM."""

from __future__ import annotations

import dataclasses
import tempfile
import unittest
from pathlib import Path

from jarvis_lite.brain.local_model.models import ModelLifecycleState
from jarvis_lite.brain.local_model.resource_policy import HeavyWorkerCoordinator
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.models import TranscriptStatus
from jarvis_lite.voice.recognition.provider import FakeSpeechRecognitionProvider
from jarvis_lite.voice.recognition.recognition_service import SpeechRecognitionService
from jarvis_lite.voice.recognition.resource_policy import acquire_stt_worker_resources


class _DummyQwen:
    def __init__(self, state: ModelLifecycleState) -> None:
        self.state = state
        self.unload_called = False

    def unload_model(self) -> None:
        self.unload_called = True
        self.state = ModelLifecycleState.UNLOADED


class TestSttResources(unittest.TestCase):
    def setUp(self) -> None:
        self._cfg = ConfigurationManager().load().config

    def test_heavy_worker_conflict_and_qwen_idle_unload(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            budget = ResourceBudgetManager(self._cfg.performance, target_dir=root)
            coord = HeavyWorkerCoordinator()

            # 1. Blocked if another worker owns slot
            self.assertTrue(coord.try_acquire("qwen_llm"))
            try:
                with self.assertRaises(SttError) as ctx:
                    acquire_stt_worker_resources(
                        config=self._cfg,
                        budget_manager=budget,
                        coordinator=coord,
                    )
                self.assertEqual(ctx.exception.code, "STT_RESOURCE_BLOCKED")
            finally:
                coord.release("qwen_llm")

            # 2. Refuses to interrupt actively generating Qwen
            busy_qwen = _DummyQwen(ModelLifecycleState.GENERATING)
            with self.assertRaises(SttError) as ctx_busy:
                acquire_stt_worker_resources(
                    config=self._cfg,
                    budget_manager=budget,
                    qwen_service=busy_qwen,
                    coordinator=coord,
                )
            self.assertEqual(ctx_busy.exception.code, "STT_RESOURCE_BLOCKED")
            self.assertFalse(busy_qwen.unload_called)

            # 3. Safely unloads idle READY Qwen when max_heavy_workers == 1
            idle_qwen = _DummyQwen(ModelLifecycleState.READY)
            res = acquire_stt_worker_resources(
                config=self._cfg,
                budget_manager=budget,
                qwen_service=idle_qwen,
                coordinator=coord,
            )
            try:
                self.assertTrue(idle_qwen.unload_called)
            finally:
                res.release()

    def test_concurrent_stt_requests_blocked(self) -> None:
        eff = dataclasses.replace(
            self._cfg,
            voice=dataclasses.replace(
                self._cfg.voice,
                stt=dataclasses.replace(
                    self._cfg.voice.stt,
                    enabled=True,
                    privacy=dataclasses.replace(self._cfg.voice.stt.privacy, allow_temporary_wav=True),
                ),
            ),
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            budget = ResourceBudgetManager(eff.performance, target_dir=root)
            prov = FakeSpeechRecognitionProvider(config=eff, delay_seconds=0.35)
            svc = SpeechRecognitionService(config=eff, project_root=root, budget_manager=budget, provider=prov)

            import threading

            results = []
            t = threading.Thread(target=lambda: results.append(svc.transcribe_pcm(pcm_bytes=b"\x01\x00" * 8000)))
            t.start()
            import time

            time.sleep(0.05)
            r2 = svc.transcribe_pcm(pcm_bytes=b"\x01\x00" * 8000)
            t.join()
            self.assertEqual(r2.status, TranscriptStatus.RESOURCE_BLOCKED)
            self.assertEqual(r2.error_code, "STT_CONCURRENT_REQUEST_BLOCKED")
            self.assertEqual(results[0].status, TranscriptStatus.TRANSCRIBED_REVIEW_REQUIRED)


if __name__ == "__main__":
    unittest.main()
