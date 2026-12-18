"""Lazy Core Audio Windows backend using Pycaw with thread-safe COM management."""

from __future__ import annotations

import contextlib
import ctypes
import platform
import warnings
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class RawAudioEndpoint:
    """Snapshot of a Core Audio playback endpoint."""

    endpoint_id: str
    friendly_name: str
    state: str
    is_default: bool
    supports_volume: bool
    supports_mute: bool
    volume_scalar: float | None
    muted: bool | None


class AudioBackendProtocol(Protocol):
    """Protocol abstracting Core Audio endpoint operations for unit testing."""

    def is_available(self) -> bool: ...

    def get_default_playback(self) -> RawAudioEndpoint | None: ...

    def list_playback_devices(self) -> list[RawAudioEndpoint]: ...

    def read_volume_and_mute(self, expected_endpoint_id: str) -> tuple[float, bool, str]: ...

    def write_volume_scalar(self, expected_endpoint_id: str, scalar: float) -> str: ...

    def write_mute(self, expected_endpoint_id: str, muted: bool) -> str: ...


@contextlib.contextmanager
def _com_apartment() -> Iterator[None]:
    """Initialize STA COM for the current thread and uninitialize only if owned."""
    if platform.system() != "Windows":
        yield
        return
    hr = ctypes.windll.ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED
    # S_OK (0) and S_FALSE (1) require balanced CoUninitialize(); RPC_E_CHANGED_MODE (<0) does not.
    should_uninit = hr in (0, 1)
    try:
        yield
    finally:
        if should_uninit:
            ctypes.windll.ole32.CoUninitialize()


def _map_device_state(raw_state: Any) -> str:
    text = str(raw_state).lower()
    if "active" in text:
        return "ACTIVE"
    if "disabled" in text:
        return "DISABLED"
    if "unplugged" in text or "disconnected" in text:
        return "DISCONNECTED"
    if "notpresent" in text or "not_present" in text:
        return "NOT_PRESENT"
    return "UNKNOWN"


class PycawAudioBackend:
    """Lazy Win32 Core Audio adapter powered by Pycaw (playback endpoints only)."""

    def _import_pycaw(self):
        from pycaw.constants import EDataFlow  # type: ignore[import-untyped]
        from pycaw.pycaw import AudioUtilities  # type: ignore[import-untyped]

        return AudioUtilities, EDataFlow

    def is_available(self) -> bool:
        if platform.system() != "Windows":
            return False
        try:
            self._import_pycaw()
            return True
        except Exception:  # noqa: BLE001
            return False

    def _get_default_speaker_device(self, AudioUtilities: Any) -> Any | None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            try:
                return AudioUtilities.GetSpeakers()
            except Exception:  # noqa: BLE001
                return None

    def get_default_playback(self) -> RawAudioEndpoint | None:
        if platform.system() != "Windows":
            return None
        AudioUtilities, _ = self._import_pycaw()
        with _com_apartment():
            spk = self._get_default_speaker_device(AudioUtilities)
            if spk is None:
                return None
            ep_id = str(getattr(spk, "id", "") or "")
            name = str(getattr(spk, "FriendlyName", "Default Playback Device") or "Default Playback Device")
            state = _map_device_state(getattr(spk, "state", "ACTIVE"))
            vol_iface = getattr(spk, "EndpointVolume", None)
            supports_vol = vol_iface is not None
            vol_scalar: float | None = None
            muted: bool | None = None
            supports_mute = False
            if vol_iface is not None:
                try:
                    vol_scalar = float(vol_iface.GetMasterVolumeLevelScalar())
                except Exception:  # noqa: BLE001
                    supports_vol = False
                try:
                    muted = bool(vol_iface.GetMute())
                    supports_mute = True
                except Exception:  # noqa: BLE001
                    supports_mute = False
            return RawAudioEndpoint(
                endpoint_id=ep_id,
                friendly_name=name,
                state=state,
                is_default=True,
                supports_volume=supports_vol,
                supports_mute=supports_mute,
                volume_scalar=vol_scalar,
                muted=muted,
            )

    def list_playback_devices(self) -> list[RawAudioEndpoint]:
        """Enumerate render/playback endpoints only (never capture/microphone)."""
        if platform.system() != "Windows":
            return []
        AudioUtilities, EDataFlow = self._import_pycaw()
        results: list[RawAudioEndpoint] = []
        with _com_apartment():
            default_dev = self._get_default_speaker_device(AudioUtilities)
            default_id = str(getattr(default_dev, "id", "") or "") if default_dev is not None else ""
            enum = AudioUtilities.GetDeviceEnumerator()
            # Enumerate eRender only, DEVICE_STATEMASK_ALL = 0xF
            col = enum.EnumAudioEndpoints(EDataFlow.eRender.value, 0x0000000F)
            count = int(col.GetCount())
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                for idx in range(count):
                    imm = col.Item(idx)
                    dev = AudioUtilities.CreateDevice(imm)
                    dev_id = str(getattr(dev, "id", "") or f"render-{idx}")
                    name = str(getattr(dev, "FriendlyName", "") or f"Playback Device {idx + 1}")
                    state = _map_device_state(getattr(dev, "state", "UNKNOWN"))
                    is_def = bool(default_id and dev_id == default_id)
                    vol_scalar: float | None = None
                    muted: bool | None = None
                    supports_vol = False
                    supports_mute = False
                    if state == "ACTIVE":
                        ep = getattr(dev, "EndpointVolume", None)
                        if ep is not None:
                            try:
                                vol_scalar = float(ep.GetMasterVolumeLevelScalar())
                                supports_vol = True
                            except Exception:  # noqa: BLE001
                                pass
                            try:
                                muted = bool(ep.GetMute())
                                supports_mute = True
                            except Exception:  # noqa: BLE001
                                pass
                    results.append(
                        RawAudioEndpoint(
                            endpoint_id=dev_id,
                            friendly_name=name,
                            state=state,
                            is_default=is_def,
                            supports_volume=supports_vol,
                            supports_mute=supports_mute,
                            volume_scalar=vol_scalar,
                            muted=muted,
                        )
                    )
        return results

    def read_volume_and_mute(self, expected_endpoint_id: str) -> tuple[float, bool, str]:
        AudioUtilities, _ = self._import_pycaw()
        with _com_apartment():
            spk = self._get_default_speaker_device(AudioUtilities)
            if spk is None:
                raise RuntimeError("NO_PLAYBACK_DEVICE: No default playback audio endpoint available.")
            cur_id = str(getattr(spk, "id", "") or "")
            if expected_endpoint_id and cur_id != expected_endpoint_id:
                raise RuntimeError(
                    f"ENDPOINT_CHANGED: Default playback device changed from '{expected_endpoint_id}' to '{cur_id}'."
                )
            ep = getattr(spk, "EndpointVolume", None)
            if ep is None:
                raise RuntimeError("ENDPOINT_UNAVAILABLE: EndpointVolume interface unavailable.")
            scalar = float(ep.GetMasterVolumeLevelScalar())
            muted = bool(ep.GetMute())
            return scalar, muted, cur_id

    def write_volume_scalar(self, expected_endpoint_id: str, scalar: float) -> str:
        AudioUtilities, _ = self._import_pycaw()
        with _com_apartment():
            spk = self._get_default_speaker_device(AudioUtilities)
            if spk is None:
                raise RuntimeError("NO_PLAYBACK_DEVICE: No default playback audio endpoint available.")
            cur_id = str(getattr(spk, "id", "") or "")
            if expected_endpoint_id and cur_id != expected_endpoint_id:
                raise RuntimeError(
                    f"ENDPOINT_CHANGED: Default playback device changed from '{expected_endpoint_id}' to '{cur_id}'."
                )
            ep = getattr(spk, "EndpointVolume", None)
            if ep is None:
                raise RuntimeError("ENDPOINT_UNAVAILABLE: EndpointVolume interface unavailable.")
            ep.SetMasterVolumeLevelScalar(float(scalar), None)
            return cur_id

    def write_mute(self, expected_endpoint_id: str, muted: bool) -> str:
        AudioUtilities, _ = self._import_pycaw()
        with _com_apartment():
            spk = self._get_default_speaker_device(AudioUtilities)
            if spk is None:
                raise RuntimeError("NO_PLAYBACK_DEVICE: No default playback audio endpoint available.")
            cur_id = str(getattr(spk, "id", "") or "")
            if expected_endpoint_id and cur_id != expected_endpoint_id:
                raise RuntimeError(
                    f"ENDPOINT_CHANGED: Default playback device changed from '{expected_endpoint_id}' to '{cur_id}'."
                )
            ep = getattr(spk, "EndpointVolume", None)
            if ep is None:
                raise RuntimeError("ENDPOINT_UNAVAILABLE: EndpointVolume interface unavailable.")
            ep.SetMute(1 if muted else 0, None)
            return cur_id
