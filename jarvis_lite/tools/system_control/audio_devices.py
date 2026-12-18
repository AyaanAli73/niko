"""Playback audio endpoint discovery and safe state conversion."""

from __future__ import annotations

from jarvis_lite.tools.system_control.models import (
    AudioEndpointInfo,
    AudioEndpointState,
)
from jarvis_lite.tools.system_control.verification import scalar_to_percent
from jarvis_lite.tools.windows_native.audio_backend import (
    AudioBackendProtocol,
    RawAudioEndpoint,
)


def to_audio_endpoint_info(raw: RawAudioEndpoint, *, role: str = "multimedia") -> AudioEndpointInfo:
    try:
        state_enum = AudioEndpointState(raw.state)
    except ValueError:
        state_enum = AudioEndpointState.UNKNOWN

    pct = scalar_to_percent(raw.volume_scalar) if raw.volume_scalar is not None else None
    return AudioEndpointInfo(
        endpoint_reference=raw.endpoint_id,
        display_name=raw.friendly_name,
        direction="playback",
        role=role if raw.is_default else "playback",
        state=state_enum,
        is_default=raw.is_default,
        supports_volume=raw.supports_volume,
        supports_mute=raw.supports_mute,
        volume_scalar=round(raw.volume_scalar, 4) if raw.volume_scalar is not None else None,
        volume_percent=pct,
        muted=raw.muted,
    )


class AudioDeviceService:
    """Read-only playback audio endpoint discovery wrapper."""

    def __init__(self, backend: AudioBackendProtocol) -> None:
        self._backend = backend

    def is_backend_available(self) -> bool:
        return self._backend.is_available()

    def get_default_endpoint(self, *, role: str = "multimedia") -> AudioEndpointInfo | None:
        raw = self._backend.get_default_playback()
        if raw is None:
            return None
        return to_audio_endpoint_info(raw, role=role)

    def list_playback_devices(self, *, role: str = "multimedia") -> list[AudioEndpointInfo]:
        return [to_audio_endpoint_info(r, role=role) for r in self._backend.list_playback_devices()]
