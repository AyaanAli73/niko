"""Tests for Part 6.3 STT privacy locks, no-silent-temp-WAV enforcement, and log redaction."""

from __future__ import annotations

import dataclasses
import logging
import tempfile
import unittest
from pathlib import Path

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.validator import validate_config_dict
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.recognition.models import (
    RecognitionRequest,
    TranscriptResult,
    TranscriptStatus,
)
from jarvis_lite.voice.recognition.provider import FakeSpeechRecognitionProvider
from jarvis_lite.voice.recognition.recognition_service import SpeechRecognitionService
from jarvis_lite.voice.recognition.temporary_workspace import create_temp_stt_workspace


class _ListHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


class TestSttPrivacyAndValidation(unittest.TestCase):
    def setUp(self) -> None:
        self._mgr = ConfigurationManager()
        self._snap = self._mgr.load()

    def test_validator_rejects_forbidden_stt_privacy_or_autonomy_overrides(self) -> None:
        forbidden = (
            ("voice.stt.use_gpu", True),
            ("voice.stt.translate", True),
            ("voice.stt.preview_only", False),
            ("voice.stt.require_asset_verification", False),
            ("voice.stt.automatic_downloads", True),
            ("voice.stt.cloud_fallback", True),
            ("voice.stt.persistent_worker", True),
            ("voice.stt.privacy.save_audio", True),
            ("voice.stt.privacy.save_transcripts", True),
            ("voice.stt.privacy.log_raw_transcript", True),
            ("voice.stt.privacy.cleanup_temporary_files", False),
            ("voice.stt.quality.automatic_action_execution", True),
            ("voice.stt.language", "hinglish"),
        )
        for path, bad_val in forbidden:
            d = get_default_config_dict()
            parts = path.split(".")
            cur = d
            for p in parts[:-1]:
                cur = cur[p]
            cur[parts[-1]] = bad_val
            issues = validate_config_dict(d, raise_on_error=False)
            self.assertTrue(issues, f"Expected config validation failure for {path}={bad_val!r}")

    def test_disallowed_temp_wav_creates_zero_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            from jarvis_lite.voice.recognition.errors import SttError

            with self.assertRaises(SttError) as ctx:
                create_temp_stt_workspace(project_root=root, allow_temporary_wav=False)
            self.assertEqual(ctx.exception.code, "STT_TEMP_WAV_NOT_ALLOWED")
            self.assertFalse((root / "data" / "voice" / "tmp").exists())

            eff = dataclasses.replace(
                self._snap.config,
                voice=dataclasses.replace(
                    self._snap.config.voice,
                    stt=dataclasses.replace(
                        self._snap.config.voice.stt,
                        enabled=True,
                        privacy=dataclasses.replace(self._snap.config.voice.stt.privacy, allow_temporary_wav=False),
                    ),
                ),
            )
            prov = FakeSpeechRecognitionProvider(config=eff)
            res = prov.transcribe(RecognitionRequest(pcm_bytes=b"\x01\x00" * 4000))
            self.assertEqual(res.status, TranscriptStatus.FAILED)
            self.assertEqual(res.error_code, "STT_TEMP_WAV_NOT_ALLOWED")

    def test_raw_transcript_excluded_from_safe_dict_and_logs(self) -> None:
        secret_phrase = "my private secret phrase 99123"
        tr = TranscriptResult(
            transcript_id="t1",
            request_id="r1",
            capture_id="c1",
            utterance_id="u1",
            provider_id="fake",
            model_id="whisper_tiny_multilingual",
            runtime_version="b5907",
            status=TranscriptStatus.TRANSCRIBED,
            requested_language="auto",
            raw_text=secret_phrase,
        )
        safe = tr.to_safe_dict(include_transcript_text=False)
        self.assertNotIn(secret_phrase, str(safe))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            eff = dataclasses.replace(
                self._snap.config,
                voice=dataclasses.replace(
                    self._snap.config.voice,
                    stt=dataclasses.replace(
                        self._snap.config.voice.stt,
                        enabled=True,
                        privacy=dataclasses.replace(self._snap.config.voice.stt.privacy, allow_temporary_wav=True),
                    ),
                ),
            )
            budget = ResourceBudgetManager(eff.performance, target_dir=root)
            prov = FakeSpeechRecognitionProvider(config=eff, raw_text=secret_phrase)
            cap_log = logging.getLogger("test.stt.privacy")
            cap_log.setLevel(logging.INFO)
            handler = _ListHandler()
            cap_log.addHandler(handler)
            try:
                svc = SpeechRecognitionService(
                    config=eff,
                    project_root=root,
                    budget_manager=budget,
                    provider=prov,
                    logger=cap_log,
                )
                svc.transcribe_pcm(pcm_bytes=b"\x01\x00" * 4000)
                joined = "\n".join(handler.messages)
                self.assertNotIn(secret_phrase, joined)
            finally:
                cap_log.removeHandler(handler)


if __name__ == "__main__":
    unittest.main()
