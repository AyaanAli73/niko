"""Non-invasive voice capture readiness and device diagnostics (never records audio)."""

from __future__ import annotations

from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.backend import AudioBackend
from jarvis_lite.voice.device_selection import select_input_device
from jarvis_lite.voice.devices import enumerate_input_devices
from jarvis_lite.voice.sounddevice_backend import SoundDeviceAudioBackend


def collect_voice_capture_diagnostics(
    config: JarvisConfig,
    *,
    backend: AudioBackend | None = None,
) -> dict[str, Any]:
    """Gather safe, read-only voice input diagnostics without opening any audio stream."""
    active_backend = backend or SoundDeviceAudioBackend()
    vcap = config.voice.capture
    backend_ready = active_backend.is_available()
    backend_err = active_backend.unavailable_reason()

    selectable: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    default_device: dict[str, Any] | None = None
    discovery_error: str | None = None

    if backend_ready:
        try:
            all_inputs = enumerate_input_devices(active_backend, include_excluded=True)
            for dev in all_inputs:
                entry = dev.to_safe_dict()
                if dev.is_selectable:
                    selectable.append(entry)
                else:
                    excluded.append(entry)
            sel = select_input_device(all_inputs, requested=vcap.device_id or vcap.input_device)
            if sel.selected is not None:
                default_device = sel.selected.to_safe_dict()
        except Exception as exc:  # noqa: BLE001
            discovery_error = str(exc)

    return {
        "capture_enabled": vcap.enabled,
        "backend": active_backend.backend_name,
        "backend_available": backend_ready,
        "backend_error": backend_err,
        "push_to_talk": vcap.push_to_talk,
        "continuous_listening": vcap.continuous_listening,
        "save_audio": vcap.save_audio,
        "allow_explicit_wav_export": vcap.diagnostics.allow_explicit_wav_export,
        "target_format": {
            "sample_rate": vcap.sample_rate,
            "channels": vcap.channels,
            "sample_width_bytes": vcap.sample_width_bytes,
            "dtype": "int16",
        },
        "selectable_microphone_count": len(selectable),
        "excluded_input_count": len(excluded),
        "selectable_microphones": selectable,
        "excluded_inputs": excluded,
        "resolved_default_device": default_device,
        "discovery_error": discovery_error,
        "stt_implemented": False,
    }
