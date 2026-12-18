"""Audio format validation and hardware stream format negotiation."""

from __future__ import annotations

from jarvis_lite.voice.backend import AudioBackend
from jarvis_lite.voice.errors import VoiceCaptureError
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioDeviceInfo, AudioFormat

ALLOWED_PCM_RATES = (16000, 48000, 44100, 32000, 24000, 22050, 8000)


def validate_pcm_format(fmt: AudioFormat) -> None:
    """Validate that an AudioFormat represents supported signed little-endian int16 PCM."""
    if fmt.sample_rate < 8000 or fmt.sample_rate > 96000:
        raise VoiceCaptureError(
            "AUDIO_FORMAT_UNSUPPORTED",
            f"Sample rate {fmt.sample_rate} Hz is outside supported range (8000..96000).",
        )
    if fmt.channels not in (1, 2):
        raise VoiceCaptureError(
            "AUDIO_FORMAT_UNSUPPORTED",
            f"Channel count {fmt.channels} is unsupported; only mono (1) or stereo (2) is supported.",
        )
    if fmt.sample_width_bytes != 2 or fmt.dtype != "int16" or fmt.endianness != "little":
        raise VoiceCaptureError(
            "AUDIO_FORMAT_UNSUPPORTED",
            "Only signed 16-bit little-endian PCM (int16) capture is supported.",
        )


def negotiate_capture_format(
    backend: AudioBackend,
    device: AudioDeviceInfo,
    *,
    preferred: AudioFormat = TARGET_CAPTURE_FORMAT,
) -> AudioFormat:
    """Negotiate the cleanest supported hardware input format, preferring 16 kHz mono int16."""
    validate_pcm_format(preferred)
    max_ch = max(1, min(2, device.max_input_channels))
    channel_candidates = [preferred.channels] + [
        c for c in (1, 2) if c != preferred.channels and c <= max_ch
    ]
    channel_candidates = [c for c in channel_candidates if 1 <= c <= max_ch]

    rate_candidates: list[int] = [preferred.sample_rate]
    if device.default_samplerate > 0 and device.default_samplerate not in rate_candidates:
        rate_candidates.append(int(device.default_samplerate))
    for rate in ALLOWED_PCM_RATES:
        if rate not in rate_candidates:
            rate_candidates.append(rate)

    # First try exact preferred channels across rates (preferring mono @ 16k -> device default -> other rates),
    # then fallback channel counts if hardware rejects mono capture.
    last_reason: str | None = None
    for ch in channel_candidates:
        for rate in rate_candidates:
            supported, reason = backend.check_format_support(
                device.device_index,
                channels=ch,
                samplerate=rate,
                dtype="int16",
            )
            if supported:
                return AudioFormat(
                    sample_rate=rate,
                    channels=ch,
                    sample_width_bytes=2,
                    endianness="little",
                    dtype="int16",
                )
            last_reason = reason

    raise VoiceCaptureError(
        "AUDIO_FORMAT_UNSUPPORTED",
        f"No compatible int16 PCM capture format supported by '{device.disambiguated_label}': {last_reason or 'unsupported format'}.",
        remediation="Verify microphone driver settings in Windows Sound Settings (16 kHz, 44.1 kHz, or 48 kHz).",
    )
