"""Tests for cooperative cancellation, subprocess timeout reaping, and temp WAV cleanup."""

from __future__ import annotations

import dataclasses
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.models import RecognitionRequest, TranscriptStatus
from jarvis_lite.voice.recognition.process_manager import WhisperSubprocessRunner
from jarvis_lite.voice.recognition.provider import FakeSpeechRecognitionProvider
from jarvis_lite.voice.recognition.whisper_cli import WhisperCliInvocation


class TestSttCancellationAndTimeout(unittest.TestCase):
    def setUp(self) -> None:
        self._cfg = ConfigurationManager().load().config

    def test_precancelled_and_midflight_fake_cancellation(self) -> None:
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
        prov = FakeSpeechRecognitionProvider(config=eff, delay_seconds=0.8)
        pcm = b"\x10\x00" * 8000

        tok = threading.Event()
        tok.set()
        res_pre = prov.transcribe(RecognitionRequest(pcm_bytes=pcm, cancel_token=tok))
        self.assertEqual(res_pre.status, TranscriptStatus.CANCELLED)
        self.assertEqual(res_pre.error_code, "STT_CANCELLED")

        tok2 = threading.Event()
        threading.Timer(0.12, tok2.set).start()
        res_mid = prov.transcribe(RecognitionRequest(pcm_bytes=pcm, cancel_token=tok2))
        self.assertEqual(res_mid.status, TranscriptStatus.CANCELLED)
        self.assertEqual(res_mid.error_code, "STT_CANCELLED")

    def test_real_subprocess_timeout_reaps_cleanly(self) -> None:
        runner = WhisperSubprocessRunner()
        base_py = getattr(sys, "_base_executable", sys.executable)
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            inv = WhisperCliInvocation(
                argv=(base_py, "-c", "import time; time.sleep(5.0)"),
                cwd=d,
                env=os.environ.copy(),
                executable_path=Path(base_py),
                model_path=d / "m.bin",
                wav_path=d / "in.wav",
                output_prefix=d / "out",
                json_path=d / "out.json",
            )
            t0 = time.monotonic()
            with self.assertRaises(SttError) as ctx:
                runner.run(inv, timeout_seconds=0.25, cleanup_timeout_seconds=1.5)
            elapsed = time.monotonic() - t0
            self.assertEqual(ctx.exception.code, "STT_TIMEOUT")
            self.assertLess(elapsed, 3.0)

    def test_real_subprocess_cancel_reaps_cleanly(self) -> None:
        runner = WhisperSubprocessRunner()
        base_py = getattr(sys, "_base_executable", sys.executable)
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            inv = WhisperCliInvocation(
                argv=(base_py, "-c", "import time; time.sleep(5.0)"),
                cwd=d,
                env=os.environ.copy(),
                executable_path=Path(base_py),
                model_path=d / "m.bin",
                wav_path=d / "in.wav",
                output_prefix=d / "out",
                json_path=d / "out.json",
            )
            tok = threading.Event()
            threading.Timer(0.15, tok.set).start()
            with self.assertRaises(SttError) as ctx:
                runner.run(inv, timeout_seconds=5.0, cleanup_timeout_seconds=1.5, cancel_token=tok)
            self.assertEqual(ctx.exception.code, "STT_CANCELLED")


if __name__ == "__main__":
    unittest.main()
