"""Trusted CPU-only command-line & environment construction for whisper-cli.exe."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from jarvis_lite.config.schema import VoiceSttConfig
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.language_policy import validate_requested_language


@dataclass(frozen=True)
class WhisperCliInvocation:
    argv: tuple[str, ...]
    cwd: Path
    env: dict[str, str]
    executable_path: Path
    model_path: Path
    wav_path: Path
    output_prefix: Path
    json_path: Path


def build_whisper_cli_invocation(
    *,
    config: VoiceSttConfig,
    executable_path: Path,
    model_path: Path,
    wav_path: Path,
    output_prefix: Path,
    language: str,
) -> WhisperCliInvocation:
    """Build strict CPU-only argv list without shell=True, translation, or arbitrary flags."""
    if config.use_gpu:
        raise SttError("STT_RUNTIME_INCOMPATIBLE", "GPU execution is disallowed; CPU-only mode is required.")
    if config.translate:
        raise SttError("STT_LANGUAGE_UNSUPPORTED", "English translation mode is disabled by policy; transcription only.")

    exe_name = executable_path.name.lower()
    if exe_name in {"whisper-command.exe", "whisper-stream.exe"}:
        raise SttError("STT_RUNTIME_INCOMPATIBLE", f"Disallowed interactive runtime executable '{executable_path.name}'.")

    valid_lang = validate_requested_language(language)
    threads = max(1, min(8, int(config.threads)))

    argv = (
        str(executable_path),
        "-m",
        str(model_path),
        "-f",
        str(wav_path),
        "-t",
        str(threads),
        "-l",
        valid_lang,
        "-ng",
        "-oj",
        "-of",
        str(output_prefix),
    )

    rt_dir = executable_path.parent
    safe_env = {
        "SystemRoot": os.environ.get("SystemRoot", r"C:\Windows"),
        "WINDIR": os.environ.get("WINDIR", r"C:\Windows"),
        "TEMP": str(wav_path.parent),
        "TMP": str(wav_path.parent),
        "PATH": str(rt_dir),
    }

    return WhisperCliInvocation(
        argv=argv,
        cwd=rt_dir,
        env=safe_env,
        executable_path=executable_path,
        model_path=model_path,
        wav_path=wav_path,
        output_prefix=output_prefix,
        json_path=Path(f"{output_prefix}.json"),
    )
