"""Unit tests for explicit opt-in, collision-safe, path-contained WAV export."""

from __future__ import annotations

import tempfile
import unittest
import wave
from dataclasses import replace
from pathlib import Path

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.voice.errors import VoiceCaptureError
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, CaptureLifecycleState, CaptureResult
from jarvis_lite.voice.wav_export import export_capture_wav
from tests.fixtures.audio.fixture_builder import generate_sine_pcm


def _export_enabled_config():
    cfg = build_config_from_dict(get_default_config_dict())
    vcap = replace(
        cfg.voice.capture,
        enabled=True,
        diagnostics=replace(cfg.voice.capture.diagnostics, allow_explicit_wav_export=True),
    )
    return replace(cfg, voice=replace(cfg.voice, capture=vcap))


def _sample_result(*, cancelled: bool = False) -> CaptureResult:
    pcm = (
        b"" if cancelled else generate_sine_pcm(sample_rate=16000, duration_seconds=0.5, channels=1)
    )
    return CaptureResult(
        success=not cancelled,
        session_id="test_sess_01",
        state=CaptureLifecycleState.CANCELLED if cancelled else CaptureLifecycleState.READY,
        error_code="CAPTURE_CANCELLED" if cancelled else None,
        message="ok",
        normalized_format=TARGET_CAPTURE_FORMAT,
        pcm_bytes=pcm,
        duration_seconds=0.0 if cancelled else 0.5,
        cancelled=cancelled,
    )


class TestWavExport(unittest.TestCase):
    def test_disabled_by_default_and_requires_explicit_flag(self) -> None:
        default_cfg = build_config_from_dict(get_default_config_dict())
        res = _sample_result()
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaises(VoiceCaptureError) as ctx:
                export_capture_wav(
                    res, config=default_cfg, project_root=Path(tmpdir), explicit_request=True
                )
            self.assertEqual(ctx.exception.error_code, "WAV_EXPORT_DISABLED")

            ex_cfg = _export_enabled_config()
            with self.assertRaises(VoiceCaptureError) as ctx2:
                export_capture_wav(
                    res, config=ex_cfg, project_root=Path(tmpdir), explicit_request=False
                )
            self.assertEqual(ctx2.exception.error_code, "WAV_EXPORT_NOT_ALLOWED")

    def test_exclusive_creation_no_overwrite_and_path_traversal_blocked(self) -> None:
        ex_cfg = _export_enabled_config()
        res = _sample_result()
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            out_path = export_capture_wav(
                res,
                config=ex_cfg,
                project_root=root,
                explicit_request=True,
                filename="smoke_sample.wav",
            )
            self.assertTrue(out_path.exists())
            with wave.open(str(out_path), "rb") as w:
                self.assertEqual(w.getnchannels(), 1)
                self.assertEqual(w.getsampwidth(), 2)
                self.assertEqual(w.getframerate(), 16000)

            with self.assertRaises(VoiceCaptureError) as ctx_dup:
                export_capture_wav(
                    res,
                    config=ex_cfg,
                    project_root=root,
                    explicit_request=True,
                    filename="smoke_sample.wav",
                )
            self.assertEqual(ctx_dup.exception.error_code, "WAV_EXPORT_FAILED")

            with self.assertRaises(VoiceCaptureError) as ctx_trav:
                export_capture_wav(
                    res,
                    config=ex_cfg,
                    project_root=root,
                    explicit_request=True,
                    filename="../escape.wav",
                )
            self.assertEqual(ctx_trav.exception.error_code, "WAV_EXPORT_NOT_ALLOWED")

            with self.assertRaises(VoiceCaptureError) as ctx_cancel:
                export_capture_wav(
                    _sample_result(cancelled=True),
                    config=ex_cfg,
                    project_root=root,
                    explicit_request=True,
                )
            self.assertEqual(ctx_cancel.exception.error_code, "WAV_EXPORT_NOT_ALLOWED")


if __name__ == "__main__":
    unittest.main()
