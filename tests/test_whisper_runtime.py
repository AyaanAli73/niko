"""Tests for whisper.cpp CPU argv policy, language validation, and interactive binary blocks."""

from __future__ import annotations

import dataclasses
import unittest
from pathlib import Path

from jarvis_lite.config.schema import VoiceSttConfig
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.language_policy import validate_requested_language
from jarvis_lite.voice.recognition.whisper_cli import build_whisper_cli_invocation


class TestWhisperRuntimeInvocation(unittest.TestCase):
    def test_language_allowlist_and_hinglish_rejection(self) -> None:
        self.assertEqual(validate_requested_language("auto"), "auto")
        self.assertEqual(validate_requested_language("EN"), "en")
        self.assertEqual(validate_requested_language("hi"), "hi")
        with self.assertRaises(SttError) as ctx:
            validate_requested_language("hinglish")
        self.assertEqual(ctx.exception.code, "STT_LANGUAGE_UNSUPPORTED")

    def test_cpu_cli_flags_and_sanitized_env(self) -> None:
        cfg = VoiceSttConfig(enabled=True, threads=2, use_gpu=False, translate=False)
        inv = build_whisper_cli_invocation(
            config=cfg,
            executable_path=Path(r"D:\ai bot\runtimes\whisper_cpp\whisper-cli.exe"),
            model_path=Path(r"D:\ai bot\models\stt\ggml-tiny.bin"),
            wav_path=Path(r"D:\ai bot\data\voice\tmp\stt_1\input.wav"),
            output_prefix=Path(r"D:\ai bot\data\voice\tmp\stt_1\output"),
            language="auto",
        )
        self.assertIn("-ng", inv.argv)
        self.assertIn("-oj", inv.argv)
        self.assertNotIn("--translate", inv.argv)
        self.assertNotIn("-tr", inv.argv)
        self.assertEqual(inv.env["PATH"], r"D:\ai bot\runtimes\whisper_cpp")

    def test_blocks_gpu_translate_and_continuous_executables(self) -> None:
        cfg_gpu = dataclasses.replace(VoiceSttConfig(), use_gpu=True)
        with self.assertRaises(SttError):
            build_whisper_cli_invocation(
                config=cfg_gpu,
                executable_path=Path("whisper-cli.exe"),
                model_path=Path("m.bin"),
                wav_path=Path("a.wav"),
                output_prefix=Path("o"),
                language="en",
            )

        cfg_tr = dataclasses.replace(VoiceSttConfig(), translate=True)
        with self.assertRaises(SttError):
            build_whisper_cli_invocation(
                config=cfg_tr,
                executable_path=Path("whisper-cli.exe"),
                model_path=Path("m.bin"),
                wav_path=Path("a.wav"),
                output_prefix=Path("o"),
                language="en",
            )

        with self.assertRaises(SttError) as ctx:
            build_whisper_cli_invocation(
                config=VoiceSttConfig(),
                executable_path=Path("whisper-stream.exe"),
                model_path=Path("m.bin"),
                wav_path=Path("a.wav"),
                output_prefix=Path("o"),
                language="en",
            )
        self.assertEqual(ctx.exception.code, "STT_RUNTIME_INCOMPATIBLE")


if __name__ == "__main__":
    unittest.main()
