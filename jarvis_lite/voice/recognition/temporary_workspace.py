"""Per-request private temporary WAV/JSON workspace with exclusive creation and guaranteed cleanup."""

from __future__ import annotations

import os
import shutil
import uuid
import wave
from dataclasses import dataclass, field
from pathlib import Path

from jarvis_lite.tools.file_control.reparse_guard import inspect_path_reparse_state
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat
from jarvis_lite.voice.recognition.errors import SttError


@dataclass
class PrivateTempSttWorkspace:
    """Isolated per-request scratch directory inside workspace data/voice/tmp/."""

    base_tmp_dir: Path
    request_dir: Path
    wav_path: Path
    output_prefix: Path
    json_path: Path
    cleaned_up: bool = False
    remaining_files: tuple[str, ...] = field(default=())

    def write_canonical_wav(self, pcm_bytes: bytes, fmt: AudioFormat = TARGET_CAPTURE_FORMAT) -> int:
        """Write canonical int16 PCM via stdlib wave using exclusive O_CREAT|O_EXCL semantics."""
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY
        fd: int | None = None
        try:
            fd = os.open(self.wav_path, flags, 0o600)
            with os.fdopen(fd, "wb") as raw_fh:
                fd = None
                with wave.open(raw_fh, "wb") as wav_writer:
                    wav_writer.setnchannels(fmt.channels)
                    wav_writer.setsampwidth(fmt.sample_width_bytes)
                    wav_writer.setframerate(fmt.sample_rate)
                    wav_writer.writeframes(pcm_bytes)
            return self.wav_path.stat().st_size
        except OSError as exc:
            raise SttError("STT_PROCESSING_FAILED", f"Failed writing temporary WAV input: {exc}") from exc
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass

    def cleanup(self) -> tuple[str, tuple[str, ...]]:
        """Remove temporary WAV, JSON, and unique request directory cleanly; report residuals honestly."""
        if not self.request_dir.exists():
            self.cleaned_up = True
            self.remaining_files = ()
            return "cleaned", ()

        try:
            shutil.rmtree(self.request_dir)
            self.cleaned_up = True
            self.remaining_files = ()
            return "cleaned", ()
        except OSError:
            leftover: list[str] = []
            try:
                for p in self.request_dir.rglob("*"):
                    if p.is_file():
                        leftover.append(str(p.name))
            except OSError:
                leftover = [self.request_dir.name]
            self.cleaned_up = False
            self.remaining_files = tuple(leftover)
            return "incomplete", tuple(leftover)


def create_temp_stt_workspace(
    *,
    project_root: Path,
    allow_temporary_wav: bool,
) -> PrivateTempSttWorkspace:
    """Create a private unique per-request directory only when transient WAV processing is authorized."""
    if not allow_temporary_wav:
        raise SttError(
            "STT_TEMP_WAV_NOT_ALLOWED",
            "whisper-cli requires a temporary local WAV file, but voice.stt.privacy.allow_temporary_wav = false.",
            remediation="Set [voice.stt.privacy].allow_temporary_wav = true (temporary files are automatically deleted after processing).",
        )

    base_tmp = (project_root / "data" / "voice" / "tmp").resolve(strict=False)
    try:
        base_tmp.relative_to(project_root.resolve())
    except ValueError as exc:
        raise SttError("STT_UNSAFE_PATH", "Temporary STT workspace escapes project root.") from exc

    base_tmp.mkdir(parents=True, exist_ok=True)
    safety = inspect_path_reparse_state(base_tmp)
    if safety.is_reparse_or_symlink or safety.is_cloud_placeholder or safety.error:
        raise SttError(
            "STT_UNSAFE_PATH",
            safety.error or "Temporary STT workspace directory involves an unsafe link or reparse point.",
        )

    req_dir = base_tmp / f"stt_{uuid.uuid4().hex[:12]}"
    os.mkdir(req_dir, 0o700)
    wav_path = req_dir / "input.wav"
    out_prefix = req_dir / "output"
    json_path = req_dir / "output.json"
    return PrivateTempSttWorkspace(
        base_tmp_dir=base_tmp,
        request_dir=req_dir,
        wav_path=wav_path,
        output_prefix=out_prefix,
        json_path=json_path,
    )
