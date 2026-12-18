"""Input device enumeration, loopback exclusion, and hardware identity fingerprinting."""

from __future__ import annotations

import hashlib
from collections import Counter

from jarvis_lite.voice.backend import AudioBackend, RawAudioDeviceRecord
from jarvis_lite.voice.models import AudioDeviceInfo

# Exclude playback/loopback capture endpoints from selectable microphones.
LOOPBACK_NAME_MARKERS: tuple[str, ...] = (
    "stereo mix",
    "what u hear",
    "wave out mix",
    "loopback",
    "pc speaker",
    "speakers (",
    "speaker (",
    "headphones (",
    "headphone (",
    "output monitor",
)


def classify_exclusion_reason(raw: RawAudioDeviceRecord) -> str | None:
    """Return an exclusion reason if a raw device is not a physical microphone endpoint."""
    if raw.max_input_channels <= 0:
        return "output_only_device"
    lowered = raw.name.strip().lower()
    for marker in LOOPBACK_NAME_MARKERS:
        if marker in lowered:
            return f"excluded_loopback_or_output_endpoint:{marker}"
    return None


def _compute_device_fingerprint(raw: RawAudioDeviceRecord, occurrence: int) -> str:
    payload = f"{raw.host_api.strip().lower()}::{raw.name.strip().lower()}::{int(round(raw.default_samplerate))}::{occurrence}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
    return f"mic_{digest}"


def enumerate_input_devices(
    backend: AudioBackend,
    *,
    include_excluded: bool = False,
) -> list[AudioDeviceInfo]:
    """Enumerate host audio input endpoints safely without activating any stream."""
    raw_devices = backend.query_devices()
    default_idx = backend.default_input_index()
    seen_counts: Counter[tuple[str, str]] = Counter()
    results: list[AudioDeviceInfo] = []

    for raw in raw_devices:
        if raw.max_input_channels <= 0:
            # Skip pure speaker/playback endpoints from microphone lists unless explicitly requested?
            # Even with include_excluded=True, skip max_input_channels == 0 so speaker-only playback isn't listed as input.
            continue
        reason = classify_exclusion_reason(raw)
        selectable = reason is None
        if not selectable and not include_excluded:
            continue
        key = (raw.host_api.strip().lower(), raw.name.strip().lower())
        occ = seen_counts[key]
        seen_counts[key] += 1
        fingerprint = _compute_device_fingerprint(raw, occ)
        suffix = f" #{occ + 1}" if occ > 0 else ""
        label = f"[{raw.host_api}] {raw.name}{suffix}"
        results.append(
            AudioDeviceInfo(
                device_index=raw.index,
                device_id=fingerprint,
                name=raw.name,
                host_api=raw.host_api,
                max_input_channels=raw.max_input_channels,
                max_output_channels=raw.max_output_channels,
                default_samplerate=int(round(raw.default_samplerate))
                if raw.default_samplerate > 0
                else 16000,
                is_default_input=(
                    default_idx is not None and raw.index == default_idx and selectable
                ),
                is_selectable=selectable,
                exclusion_reason=reason,
                disambiguated_label=label,
            )
        )
    return results
