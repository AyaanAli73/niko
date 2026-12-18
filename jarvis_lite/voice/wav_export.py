"""Collision-safe, explicit opt-in WAV export for voice capture diagnostics."""

from __future__ import annotations

import os
import uuid
import wave
from pathlib import Path

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.errors import VoiceCaptureError
from jarvis_lite.voice.models import AudioFormat, CaptureLifecycleState, CaptureResult


def _is_within_directory(candidate: Path, base_dir: Path) -> bool:
    try:
        candidate.resolve(strict=False).relative_to(base_dir.resolve(strict=False))
        return True
    except ValueError:
        return False


def _ensure_no_reparse_components(path: Path, stop_at: Path) -> None:
    resolved_stop = stop_at.resolve(strict=False)
    cur = path
    while True:
        if cur.exists() and cur.is_symlink():
            raise VoiceCaptureError(
                "WAV_EXPORT_NOT_ALLOWED",
                f"Export path '{cur.name}' involves a symbolic link or reparse point, which is forbidden.",
            )
        if cur.resolve(strict=False) == resolved_stop:
            break
        parent = cur.parent
        if parent == cur:
            break
        cur = parent


def export_capture_wav(
    result: CaptureResult,
    *,
    config: JarvisConfig,
    project_root: Path,
    explicit_request: bool = False,
    filename: str | None = None,
) -> Path:
    """Export captured PCM audio to an approved local WAV file with strict privacy guards."""
    vcap = config.voice.capture
    diag = vcap.diagnostics

    if not diag.allow_explicit_wav_export:
        raise VoiceCaptureError(
            "WAV_EXPORT_DISABLED",
            "Explicit diagnostic WAV export is disabled (voice.capture.diagnostics.allow_explicit_wav_export = false).",
            remediation="Set allow_explicit_wav_export = true in [voice.capture.diagnostics] when diagnostic WAV saving is intentionally needed.",
        )

    if diag.require_explicit_export_flag and not explicit_request:
        raise VoiceCaptureError(
            "WAV_EXPORT_NOT_ALLOWED",
            "WAV export refused because explicit_request flag was not set.",
            remediation="Pass explicit_request=True / --export-wav to authorize saving audio to disk.",
        )

    if result.cancelled or result.state in {
        CaptureLifecycleState.CANCELLED,
        CaptureLifecycleState.FAILED,
        CaptureLifecycleState.DISCARDED,
    }:
        raise VoiceCaptureError(
            "WAV_EXPORT_NOT_ALLOWED",
            f"Cannot export incomplete, cancelled, failed, or discarded recording (state={result.state.value}).",
        )

    if not result.pcm_bytes or result.normalized_format is None:
        raise VoiceCaptureError(
            "WAV_EXPORT_FAILED",
            "No captured PCM audio bytes are available to export.",
        )

    fmt: AudioFormat = result.normalized_format
    max_bytes = fmt.expected_bytes(diag.max_export_seconds)
    pcm_to_write = result.pcm_bytes
    if max_bytes > 0 and len(pcm_to_write) > max_bytes:
        raise VoiceCaptureError(
            "WAV_EXPORT_NOT_ALLOWED",
            f"Recording exceeds max_export_seconds ({diag.max_export_seconds}s).",
        )

    export_rel = Path(diag.export_directory)
    if export_rel.is_absolute():
        raise VoiceCaptureError(
            "WAV_EXPORT_NOT_ALLOWED",
            "Diagnostic WAV export_directory must be a relative path inside the JARVIS project workspace.",
        )

    approved_dir = (project_root / export_rel).resolve(strict=False)
    if not _is_within_directory(approved_dir, project_root):
        raise VoiceCaptureError(
            "WAV_EXPORT_NOT_ALLOWED",
            "Diagnostic WAV export directory escapes project root boundary.",
        )

    approved_dir.mkdir(parents=True, exist_ok=True)
    _ensure_no_reparse_components(approved_dir, project_root)

    safe_stem = (filename or f"voice_{result.session_id}_{uuid.uuid4().hex[:8]}").strip()
    if not safe_stem or "/" in safe_stem or "\\" in safe_stem or ".." in safe_stem:
        raise VoiceCaptureError(
            "WAV_EXPORT_NOT_ALLOWED",
            f"Unsafe WAV filename '{safe_stem}'.",
        )
    if not safe_stem.lower().endswith(".wav"):
        safe_stem = f"{safe_stem}.wav"

    target_path = approved_dir / safe_stem
    if not _is_within_directory(target_path, approved_dir):
        raise VoiceCaptureError(
            "WAV_EXPORT_NOT_ALLOWED",
            "Target WAV path escaped approved recording directory.",
        )

    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY

    fd: int | None = None
    try:
        fd = os.open(target_path, flags, 0o600)
        with os.fdopen(fd, "wb") as raw_fh:
            fd = None
            with wave.open(raw_fh, "wb") as wav_writer:
                wav_writer.setnchannels(fmt.channels)
                wav_writer.setsampwidth(fmt.sample_width_bytes)
                wav_writer.setframerate(fmt.sample_rate)
                wav_writer.writeframes(pcm_to_write)
    except FileExistsError as exc:
        raise VoiceCaptureError(
            "WAV_EXPORT_FAILED",
            f"Target WAV file '{target_path.name}' already exists; overwriting is forbidden.",
        ) from exc
    except OSError as exc:
        raise VoiceCaptureError(
            "WAV_EXPORT_FAILED",
            f"Failed to write diagnostic WAV file: {exc}",
        ) from exc
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass

    return target_path
