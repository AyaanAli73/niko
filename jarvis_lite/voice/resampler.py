"""Pure-Python anti-aliased PCM downmix and sample-rate conversion (no NumPy / audioop)."""

from __future__ import annotations

import math
from array import array

from jarvis_lite.voice.errors import VoiceCaptureError
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat


def _clamp_int16(val: int) -> int:
    if val > 32767:
        return 32767
    if val < -32768:
        return -32768
    return val


def downmix_to_mono_int16(pcm_bytes: bytes, channels: int) -> bytes:
    """Downmix interleaved little-endian int16 PCM to mono using wide integer math."""
    if channels == 1:
        if len(pcm_bytes) % 2 != 0:
            raise VoiceCaptureError(
                "AUDIO_FORMAT_UNSUPPORTED", "Mono PCM byte length must be a multiple of 2."
            )
        return pcm_bytes
    if channels != 2:
        raise VoiceCaptureError(
            "AUDIO_FORMAT_UNSUPPORTED", f"Unsupported channel count {channels} for mono downmix."
        )
    if len(pcm_bytes) % 4 != 0:
        raise VoiceCaptureError(
            "AUDIO_FORMAT_UNSUPPORTED", "Stereo PCM byte length must be a multiple of 4."
        )
    if not pcm_bytes:
        return b""

    src = array("h")
    src.frombytes(pcm_bytes)
    left = src[0::2]
    right = src[1::2]
    out = array("h", (_clamp_int16((l_val + r_val) >> 1) for l_val, r_val in zip(left, right)))
    return out.tobytes()


def _build_sinc_lut(
    *,
    cutoff_ratio: float,
    half_width: int = 8,
    phase_steps: int = 256,
) -> list[list[float]]:
    """Build quantized windowed-sinc low-pass kernel lookup table indexed by fractional phase."""
    two_fc = 2.0 * min(0.49, max(0.05, cutoff_ratio))
    lut: list[list[float]] = []
    window_denom = float(half_width)
    for p in range(phase_steps):
        frac = p / float(phase_steps)
        taps: list[float] = []
        weight_sum = 0.0
        for m in range(-half_width, half_width + 1):
            dist = float(m) - frac
            norm_pos = abs(dist) / window_denom
            if norm_pos >= 1.0:
                w = 0.0
            else:
                # Hann window for smooth low-pass rolloff with finite support.
                w = 0.5 * (1.0 + math.cos(math.pi * norm_pos))
            if abs(dist) < 1e-12:
                s = two_fc
            else:
                x = math.pi * two_fc * dist
                s = two_fc * (math.sin(x) / x)
            coeff = s * w
            taps.append(coeff)
            weight_sum += coeff
        inv_sum = 1.0 / weight_sum if abs(weight_sum) > 1e-12 else 1.0
        lut.append([c * inv_sum for c in taps])
    return lut


def resample_mono_int16(
    pcm_bytes: bytes,
    src_rate: int,
    dst_rate: int = 16000,
) -> bytes:
    """Resample mono little-endian int16 PCM cleanly, anti-aliased when downsampling."""
    if len(pcm_bytes) % 2 != 0:
        raise VoiceCaptureError("AUDIO_FORMAT_UNSUPPORTED", "Mono PCM byte length must be even.")
    if src_rate <= 0 or dst_rate <= 0:
        raise VoiceCaptureError("AUDIO_FORMAT_UNSUPPORTED", "Sample rates must be positive.")
    if src_rate == dst_rate or not pcm_bytes:
        return pcm_bytes

    src = array("h")
    src.frombytes(pcm_bytes)
    n_in = len(src)
    if n_in == 0:
        return b""

    n_out = max(1, int(round(n_in * dst_rate / src_rate)))
    step = src_rate / float(dst_rate)

    if src_rate > dst_rate:
        # Bandlimited windowed-sinc kernel prevents high-frequency aliasing on downsampling.
        half_width = 8
        phase_steps = 256
        cutoff_ratio = 0.45 * (dst_rate / float(src_rate))
        lut = _build_sinc_lut(
            cutoff_ratio=cutoff_ratio, half_width=half_width, phase_steps=phase_steps
        )
        out = array("h", [0] * n_out)
        n_max = n_in - 1
        for i in range(n_out):
            pos = i * step
            center = int(pos)
            frac = pos - center
            phase_idx = int(frac * phase_steps)
            if phase_idx >= phase_steps:
                phase_idx = phase_steps - 1
            kernel = lut[phase_idx]
            acc = 0.0
            base = center - half_width
            # Fast interior branch without boundary clamping
            if base >= 0 and (center + half_width) <= n_max:
                for k_idx, tap in enumerate(kernel):
                    acc += src[base + k_idx] * tap
            else:
                for k_idx, tap in enumerate(kernel):
                    s_idx = base + k_idx
                    if s_idx < 0:
                        s_idx = 0
                    elif s_idx > n_max:
                        s_idx = n_max
                    acc += src[s_idx] * tap
            out[i] = _clamp_int16(int(round(acc)))
        return out.tobytes()

    # Upsampling: clean linear interpolation preserving duration and amplitude.
    out = array("h", [0] * n_out)
    n_max = n_in - 1
    for i in range(n_out):
        pos = i * step
        idx0 = int(pos)
        if idx0 >= n_max:
            out[i] = src[n_max]
        else:
            frac = pos - idx0
            v = src[idx0] * (1.0 - frac) + src[idx0 + 1] * frac
            out[i] = _clamp_int16(int(round(v)))
    return out.tobytes()


def normalize_pcm_to_target(
    pcm_bytes: bytes,
    source_format: AudioFormat,
    target_format: AudioFormat = TARGET_CAPTURE_FORMAT,
) -> tuple[bytes, bool]:
    """Convert raw PCM bytes from native capture format to target 16 kHz mono int16."""
    if source_format.sample_width_bytes != 2 or target_format.sample_width_bytes != 2:
        raise VoiceCaptureError(
            "AUDIO_FORMAT_UNSUPPORTED", "Only 16-bit PCM normalization is supported."
        )
    if target_format.channels != 1:
        raise VoiceCaptureError(
            "AUDIO_FORMAT_UNSUPPORTED", "Normalized target format must be mono."
        )
    if (
        source_format.channels == target_format.channels
        and source_format.sample_rate == target_format.sample_rate
    ):
        return pcm_bytes, False

    mono = downmix_to_mono_int16(pcm_bytes, source_format.channels)
    resampled = resample_mono_int16(mono, source_format.sample_rate, target_format.sample_rate)
    return resampled, True
