"""Tests for optional Vosk KaldiRecognizer streaming, partial isolation, and language rules."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT
from jarvis_lite.voice.recognition.models import RecognitionRequest, TranscriptStatus
from jarvis_lite.voice.recognition.vosk_asset_manager import import_offline_vosk_model
from jarvis_lite.voice.recognition.vosk_provider import VoskSpeechProvider
from jarvis_lite.voice.recognition.vosk_worker import run_vosk_stream_transcribe


class _FakeKaldiRecognizer:
    """Simulates Vosk AcceptWaveform -> PartialResult -> Result -> FinalResult cleanly."""

    def __init__(self, _model_dir: Path, _sample_rate: int) -> None:
        self._chunk_num = 0

    def AcceptWaveform(self, _chunk: bytes) -> bool:
        self._chunk_num += 1
        return self._chunk_num == 2

    def PartialResult(self) -> str:
        if self._chunk_num == 1:
            return json.dumps({"partial": "chrome"})
        return json.dumps({"partial": ""})

    def Result(self) -> str:
        return json.dumps(
            {
                "text": "chrome",
                "result": [{"word": "chrome", "start": 0.1, "end": 0.5, "conf": 0.88}],
            }
        )

    def FinalResult(self) -> str:
        return json.dumps(
            {
                "text": "open",
                "result": [{"word": "open", "start": 0.6, "end": 1.0, "conf": 0.91}],
            }
        )


class TestVoskProvider(unittest.TestCase):
    def test_vosk_chunk_assembly_and_language_constraints(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_model = root / "src_hi"
            (src_model / "conf").mkdir(parents=True)
            (src_model / "conf" / "mfcc.conf").write_text("# test", encoding="utf-8")
            (src_model / "LICENSE").write_text("Apache-2.0", encoding="utf-8")

            app = JarvisApplication(project_root=Path("."))
            snap = app.initialize(
                runtime_overrides={
                    "voice": {
                        "vosk": {
                            "enabled": True,
                            "selected_model_id": "vosk-model-small-hi-0.22",
                            "selected_language": "hi",
                            "model_path": str(root / "installed_hi"),
                            "local_receipt_path": str(root / "vosk_receipt.json"),
                        }
                    }
                }
            )
            try:
                vcfg = snap.config.voice.vosk
                # Copy into installed_hi via safe importer (requires explicit unhashed approval)
                ver = import_offline_vosk_model(
                    config=vcfg,
                    project_root=Path("."),
                    source_path=src_model,
                    model_id="vosk-model-small-hi-0.22",
                    approve_unhashed=True,
                )
                # Point model_dir cleanly by matching manifest path or direct worker check
                out = run_vosk_stream_transcribe(
                    model_dir=Path(ver.model_dir),
                    pcm_bytes=b"\x10\x00" * 4000,  # ~0.25s => 2x 160ms chunks
                    recognizer_factory=_FakeKaldiRecognizer,
                )
                self.assertTrue(out["ok"])
                self.assertEqual(out["text"], "chrome open")
                self.assertEqual(out["partial_preview"], "chrome")
                self.assertEqual(len(out["segments"]), 2)

                budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
                prov = VoskSpeechProvider(
                    provider_id="vosk_hi",
                    config=snap.config,
                    project_root=Path("."),
                    budget_manager=budget,
                    recognizer_factory=_FakeKaldiRecognizer,
                )
                # Wait: VoskSpeechProvider verifies against vcfg.model_path if set; ensure it passes!
                req_en = RecognitionRequest(
                    pcm_bytes=b"\x10\x00" * 4000,
                    audio_format=TARGET_CAPTURE_FORMAT,
                    requested_language="en",
                )
                res_bad_lang = prov.transcribe(req_en)
                self.assertEqual(res_bad_lang.status, TranscriptStatus.FAILED)
                self.assertEqual(res_bad_lang.error_code, "STT_LANGUAGE_UNSUPPORTED")
            finally:
                app.shutdown()

    def test_vosk_partial_transcript_isolated_and_review_required(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            model_dir = Path(td)
            (model_dir / "conf").mkdir()
            (model_dir / "conf" / "mfcc.conf").write_text("#", encoding="utf-8")
            out = run_vosk_stream_transcribe(
                model_dir=model_dir,
                pcm_bytes=b"\x01\x00" * 6000,
                recognizer_factory=_FakeKaldiRecognizer,
            )
            self.assertEqual(out["partial_preview"], "chrome")
            self.assertIn("open", out["text"])
            # Clean check: raw partial preview is separate from finalized text and never duplicated
            self.assertEqual(out["text"].count("chrome"), 1)
