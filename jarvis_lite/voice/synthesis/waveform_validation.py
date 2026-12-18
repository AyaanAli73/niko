"""Strict audio waveform validation, float32->PCM16 packing, and exclusive opt-in WAV export."""

from __future__ import annotations

import math
import os
import struct
import wave
from pathlib import Path
from typing import Iterable

from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.synthesis.models import SpeechWaveform


def validate_and_pack_waveform(
    samples: Iterable[float],
    *,
    sample_rate: int = 24000,
    channels: int = 1,
    max_seconds: float = 30.0,
) -> SpeechWaveform:
    """Validate finite non-empty mono waveform within duration limits and pack signed PCM16 cleanly."""
    if sample_rate <= 0 or channels != 1:
        raise TtsError(
            "TTS_WAVEFORM_INVALID",
            f"Unsupported TTS waveform shape (sample_rate={sample_rate}, channels={channels}; expected mono).",
        )

    vals = [float(s) for s in samples]
    if not vals:
        raise TtsError("TTS_WAVEFORM_INVALID", "Synthesis generated empty waveform (0 frames).")

    frame_count = len(vals)
    duration_ms = (frame_count / float(sample_rate)) * 1000.0
    max_ms = float(max_seconds) * 1000.0
    if duration_ms > max_ms:
        raise TtsError(
            "TTS_DURATION_EXCEEDED",
            f"Generated audio duration {duration_ms / 1000.0:.2f}s exceeds maximum {max_seconds:.1f}s.",
        )

    peak_abs = 0.0
    clipped = 0
    pcm_int16: list[int] = []
    for s in vals:
        if not math.isfinite(s):
            raise TtsError("TTS_WAVEFORM_INVALID", "Generated waveform contains NaN/Inf sample values.")
        a = abs(s)
        if a > peak_abs:
            peak_abs = a
        if a > 1.0:
            clipped += 1
        clamped = max(-1.0, min(1.0, s))
        scaled = int(round(clamped * 32767.0))
        scaled = max(-32768, min(32767, scaled))
        pcm_int16.append(scaled)

    pcm_bytes = struct.pack(f"<{frame_count}h", *pcm_int16)
    return SpeechWaveform(
        sample_rate=int(sample_rate),
        channels=int(channels),
        frame_count=frame_count,
        duration_ms=duration_ms,
        peak_abs=peak_abs,
        clipped_samples=clipped,
        pcm16_bytes=pcm_bytes,
    )


def validate_pcm16_waveform(
    pcm16_bytes: bytes,
    *,
    sample_rate: int = 22050,
    channels: int = 1,
    max_seconds: float = 30.0,
) -> SpeechWaveform:
    """Validate pre-packed signed 16-bit PCM bytes (e.g. from Windows SAPI SpMemoryStream)."""
    if not pcm16_bytes or len(pcm16_bytes) % 2 != 0:
        raise TtsError("TTS_WAVEFORM_INVALID", "PCM16 waveform payload is empty or unaligned.")
    if sample_rate <= 0 or channels != 1:
        raise TtsError("TTS_WAVEFORM_INVALID", f"Invalid PCM16 format (rate={sample_rate}, ch={channels}).")

    frame_count = len(pcm16_bytes) // 2
    duration_ms = (frame_count / float(sample_rate)) * 1000.0
    if duration_ms > float(max_seconds) * 1000.0:
        raise TtsError(
            "TTS_DURATION_EXCEEDED",
            f"Generated SAPI audio duration {duration_ms / 1000.0:.2f}s exceeds max {max_seconds:.1f}s.",
        )

    samples = struct.unpack(f"<{frame_count}h", pcm16_bytes)
    peak_i = max(abs(x) for x in samples)
    return SpeechWaveform(
        sample_rate=int(sample_rate),
        channels=1,
        frame_count=frame_count,
        duration_ms=duration_ms,
        peak_abs=peak_i / 32768.0,
        clipped_samples=sum(1 for x in samples if abs(x) >= 32767),
        pcm16_bytes=pcm16_bytes,
    )


def export_tts_wav(
    waveform: SpeechWaveform,
    *,
    export_dir: Path,
    filename: str,
    allow_export: bool,
) -> Path:
    """Save diagnostic WAV strictly inside export_dir with O_CREAT|O_EXCL (never overwrites)."""
    if not allow_export:
        raise TtsError(
            "TTS_DOWNLOAD_NOT_AUTHORIZED",
            "Diagnostic WAV export is disabled ([voice.tts.playback].allow_explicit_wav_export = false).",
        )
    safe_name = Path(filename).name
    if not safe_name.lower().endswith(".wav") or safe_name != filename:
        raise TtsError("TTS_UNSAFE_PATH", f"Unsafe WAV export filename '{filename}'.")
    export_root = Path(export_dir).resolve()
    export_root.mkdir(parents=True, exist_ok=True)
    target = (export_root / safe_name).resolve()
    if not target.is_relative_to(export_root):
        raise TtsError("TTS_UNSAFE_PATH", "Export target escaped configured TTS directory.")

    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    fd = os.open(str(target), flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh, wave.open(fh, "wb") as wf:
            wf.setnchannels(waveform.channels)
            wf.setsampwidth(2)
            wf.setframerate(waveform.sample_rate)
            wf.writeframes(waveform.pcm16_bytes)
    except Exception:
        if target.exists():
            try:
                target.unlink()
            except OSError:
                pass
        raise
    return target


def concat_pcm16_segments(
    segments_with_pause: list[tuple[SpeechWaveform, int]],
    *,
    max_seconds: float = 30.0,
) -> SpeechWaveform:
    """Join validated mono SpeechWaveforms separated by bounded zero-amplitude PCM16 silence."""
    if not segments_with_pause:
        raise TtsError("TTS_WAVEFORM_INVALID", "No synthesized segments to stitch.")
    target_rate = segments_with_pause[0][0].sample_rate
    chunks: list[bytes] = []
    for wf, pause_ms in segments_with_pause:
        if wf.sample_rate != target_rate or wf.channels != 1:
            raise TtsError(
                "TTS_WAVEFORM_INVALID",
                f"Mismatched segment sample rates ({wf.sample_rate} vs {target_rate}); cannot stitch safely.",
            )
        chunks.append(wf.pcm16_bytes)
        bounded_pause = max(0, min(int(pause_ms), 2000))
        if bounded_pause > 0:
            silence_frames = int(round((bounded_pause / 1000.0) * target_rate))
            chunks.append(b"\x00\x00" * silence_frames)
    combined = b"".join(chunks)
    return validate_pcm16_waveform(combined, sample_rate=target_rate, channels=1, max_seconds=max_seconds)
