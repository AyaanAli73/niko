"""Real Windows microphone backend built on sounddevice (PortAudio) without NumPy."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from jarvis_lite.voice.backend import AudioBackend, AudioStreamHandle, RawAudioDeviceRecord
from jarvis_lite.voice.errors import VoiceCaptureError


def _classify_portaudio_message(exc: Exception) -> str:
    msg = str(exc).lower()
    if any(k in msg for k in ("access is denied", "permission", "privacy", "0x80070005")):
        return "MICROPHONE_PERMISSION_DENIED"
    if any(
        k in msg
        for k in ("invalid sample rate", "invalid number of channels", "sample format", "format")
    ):
        return "AUDIO_FORMAT_UNSUPPORTED"
    if any(
        k in msg
        for k in (
            "unanticipated host error",
            "device unavailable",
            "device not found",
            "invalid device",
            "disconnected",
        )
    ):
        return "MICROPHONE_DISCONNECTED"
    return "AUDIO_STREAM_START_FAILED"


class SoundDeviceStreamHandle(AudioStreamHandle):
    """Owns a sounddevice.RawInputStream instance."""

    def __init__(self, raw_stream: Any) -> None:
        self._raw_stream = raw_stream
        self._closed = False

    def start(self) -> None:
        if self._closed:
            raise VoiceCaptureError("AUDIO_STREAM_START_FAILED", "Stream already closed.")
        try:
            self._raw_stream.start()
        except Exception as exc:  # noqa: BLE001
            code = _classify_portaudio_message(exc)
            raise VoiceCaptureError(
                code,
                f"Failed to start microphone audio stream: {exc}",
                remediation="Verify microphone availability, Windows privacy permissions, and sample rate.",
            ) from exc

    def stop(self) -> None:
        if self._closed:
            return
        try:
            if getattr(self._raw_stream, "active", False):
                self._raw_stream.stop()
        except Exception:  # noqa: BLE001
            pass

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._raw_stream.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            self._raw_stream.close()
        except Exception:  # noqa: BLE001
            pass

    @property
    def is_active(self) -> bool:
        if self._closed:
            return False
        try:
            return bool(getattr(self._raw_stream, "active", False))
        except Exception:  # noqa: BLE001
            return False


class SoundDeviceAudioBackend(AudioBackend):
    """Lazy-loaded PortAudio backend via sounddevice.RawInputStream."""

    backend_name: str = "sounddevice"

    def __init__(self) -> None:
        self._sd: Any = None
        self._import_error: str | None = None

    def _ensure_sd(self) -> Any:
        if self._sd is not None:
            return self._sd
        if self._import_error is not None:
            raise VoiceCaptureError(
                "AUDIO_BACKEND_UNAVAILABLE",
                f"sounddevice backend unavailable: {self._import_error}",
                remediation="Install compatible sounddevice wheel inside the project .venv.",
            )
        try:
            import sounddevice as sd  # type: ignore[import-untyped]
        except Exception as exc:  # noqa: BLE001
            self._import_error = f"{type(exc).__name__}: {exc}"
            raise VoiceCaptureError(
                "AUDIO_BACKEND_UNAVAILABLE",
                f"sounddevice backend unavailable: {self._import_error}",
                remediation="Install compatible sounddevice wheel inside the project .venv.",
            ) from exc
        self._sd = sd
        return sd

    def is_available(self) -> bool:
        try:
            self._ensure_sd()
            return True
        except VoiceCaptureError:
            return False

    def unavailable_reason(self) -> str | None:
        if self.is_available():
            return None
        return self._import_error or "sounddevice library unavailable"

    def query_devices(self) -> list[RawAudioDeviceRecord]:
        sd = self._ensure_sd()
        try:
            hostapis = sd.query_hostapis()
            devices = sd.query_devices()
        except Exception as exc:  # noqa: BLE001
            raise VoiceCaptureError(
                "AUDIO_BACKEND_UNAVAILABLE",
                f"Unable to query host audio devices: {exc}",
            ) from exc

        results: list[RawAudioDeviceRecord] = []
        for idx, dev in enumerate(devices):
            hostapi_idx = int(dev.get("hostapi", 0))
            host_name = (
                str(hostapis[hostapi_idx].get("name", f"HostAPI-{hostapi_idx}"))
                if 0 <= hostapi_idx < len(hostapis)
                else "Unknown"
            )
            results.append(
                RawAudioDeviceRecord(
                    index=idx,
                    name=str(dev.get("name", f"Device {idx}")),
                    host_api=host_name,
                    max_input_channels=int(dev.get("max_input_channels", 0)),
                    max_output_channels=int(dev.get("max_output_channels", 0)),
                    default_samplerate=float(dev.get("default_samplerate", 0.0)),
                )
            )
        return results

    def default_input_index(self) -> int | None:
        sd = self._ensure_sd()
        try:
            default_dev = sd.default.device
            if isinstance(default_dev, int):
                return int(default_dev) if default_dev >= 0 else None
            # sounddevice.default.device is an _InputOutputPair (supports indexing [0]).
            idx = int(default_dev[0])
            if idx >= 0:
                return idx
        except Exception:  # noqa: BLE001
            pass
        # Fallback: query PortAudio's default_input_device from hostapi table if needed
        try:
            info = sd.query_devices(kind="input")
            idx = int(info.get("index", -1)) if isinstance(info, dict) else -1
            return idx if idx >= 0 else None
        except Exception:  # noqa: BLE001
            return None

    def check_format_support(
        self,
        device_index: int,
        *,
        channels: int,
        samplerate: int,
        dtype: str = "int16",
    ) -> tuple[bool, str | None]:
        sd = self._ensure_sd()
        try:
            sd.check_input_settings(
                device=device_index,
                channels=channels,
                samplerate=float(samplerate),
                dtype=dtype,
            )
            return True, None
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)

    def open_input_stream(
        self,
        *,
        device_index: int,
        samplerate: int,
        channels: int,
        blocksize: int,
        dtype: str,
        callback: Callable[[bytes, int, bool], None],
    ) -> AudioStreamHandle:
        sd = self._ensure_sd()

        def _raw_callback(indata: Any, frames: int, _time_info: Any, status: Any) -> None:
            overflow = bool(getattr(status, "input_overflow", False))
            # Convert CFFI raw buffer directly to immutable bytes without NumPy.
            callback(bytes(indata), int(frames), overflow)

        try:
            raw_stream = sd.RawInputStream(
                device=device_index,
                samplerate=float(samplerate),
                blocksize=blocksize,
                channels=channels,
                dtype=dtype,
                callback=_raw_callback,
            )
        except Exception as exc:  # noqa: BLE001
            code = _classify_portaudio_message(exc)
            raise VoiceCaptureError(
                code,
                f"Failed to open microphone input stream: {exc}",
                remediation="Verify the selected microphone is connected and supports input capture.",
            ) from exc
        return SoundDeviceStreamHandle(raw_stream)
