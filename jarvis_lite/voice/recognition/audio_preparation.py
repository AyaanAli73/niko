"""Canonical PCM validation and quality admission before Whisper subprocess invocation."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_lite.config.schema import VoiceSttConfig
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.models import RecognitionRequest


@dataclass(frozen=True)
class PreparedAudioInput:
    pcm_bytes: bytes
    audio_format: AudioFormat
    audio_duration_ms: float
    sample_count: int
    vad_uncertain: bool
    warnings: tuple[str, ...] = ()


def validate_and_prepare_audio(
    request: RecognitionRequest,
    *,
    config: VoiceSttConfig,
) -> PreparedAudioInput:
    """Verify canonical 16 kHz / mono / int16 PCM, duration limits, cancellation, and quality."""
    fmt = request.audio_format
    if (
        fmt.sample_rate != TARGET_CAPTURE_FORMAT.sample_rate
        or fmt.channels != TARGET_CAPTURE_FORMAT.channels
        or fmt.sample_width_bytes != TARGET_CAPTURE_FORMAT.sample_width_bytes
        or fmt.dtype != "int16"
        or fmt.endianness != "little"
    ):
        raise SttError(
            "STT_AUDIO_REJECTED",
            (
                f"Whisper STT requires canonical 16000 Hz / 1 ch / int16 PCM; received "
                f"{fmt.sample_rate} Hz / {fmt.channels} ch / {fmt.dtype}."
            ),
        )

    if request.cancel_token is not None and (
        bool(getattr(request.cancel_token, "is_cancelled", False))
        or (callable(getattr(request.cancel_token, "is_set", None)) and request.cancel_token.is_set())
    ):
        raise SttError("STT_CANCELLED", "Recognition request cancelled before audio admission.")

    pcm = request.pcm_bytes
    if not pcm or len(pcm) % 2 != 0:
        raise SttError("STT_AUDIO_REJECTED", "Audio PCM payload is empty or improperly frame-aligned.")

    # Enforce VAD quality boundaries cleanly
    flags = set(request.vad_quality_flags)
    if config.quality.reject_corrupted_audio and (
        "INCOMPLETE_CAPTURE" in flags or "INPUT_OVERFLOW" in flags
    ):
        raise SttError(
            "STT_AUDIO_REJECTED",
            f"Materially corrupted or overflowed capture rejected ({', '.join(sorted(flags))}).",
        )

    if request.vad_no_speech and not request.vad_uncertain:
        raise SttError(
            "STT_AUDIO_REJECTED",
            "VAD detected no acoustic speech activity; skipping recognizer to avoid silence hallucinations.",
        )

    sample_count = len(pcm) // 2
    duration_ms = (sample_count / float(TARGET_CAPTURE_FORMAT.sample_rate)) * 1000.0
    max_ms = float(config.maximum_audio_seconds) * 1000.0
    if duration_ms > max_ms + 50.0:
        raise SttError(
            "STT_AUDIO_REJECTED",
            f"Audio duration {duration_ms / 1000.0:.2f}s exceeds configured maximum {config.maximum_audio_seconds}s.",
        )
    if sample_count < 1600:  # < 100 ms
        raise SttError(
            "STT_AUDIO_REJECTED",
            f"Audio duration {duration_ms:.1f} ms is too short for reliable Whisper transcription (< 100 ms).",
        )

    warnings: list[str] = []
    if request.vad_uncertain:
        warnings.append("VAD boundaries were uncertain; transcript requires review before acting.")
    if "UTTERANCE_POSSIBLY_TRUNCATED" in flags:
        warnings.append("Audio may have truncated at hard recording duration limit.")
    if "EXCESSIVE_BACKGROUND_NOISE" in flags:
        warnings.append("Excessive background noise detected; transcription may contain errors.")
    if "CLIPPING_DETECTED" in flags:
        warnings.append("Input clipping detected in audio capture.")

    return PreparedAudioInput(
        pcm_bytes=pcm,
        audio_format=TARGET_CAPTURE_FORMAT,
        audio_duration_ms=round(duration_ms, 2),
        sample_count=sample_count,
        vad_uncertain=request.vad_uncertain,
        warnings=tuple(warnings),
    )
