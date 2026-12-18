"""Lightweight, read-only audio device enumeration."""

from __future__ import annotations

import json
import platform
import subprocess
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class AudioDeviceInfo:
    """Enumerated audio capture and playback devices."""

    capture_devices: list[str] = field(default_factory=list)
    playback_devices: list[str] = field(default_factory=list)
    default_capture_device: str | None = None
    default_playback_device: str | None = None
    enumeration_status: str = "unavailable"
    verification_status: str = "manual_verification_required"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


def _query_windows_audio_endpoints(timeout_sec: int = 5) -> list[str] | None:
    """Query active Windows AudioEndpoint friendly names via PowerShell."""
    if platform.system() != "Windows":
        return None
    cmd = (
        "Get-PnpDevice -Class AudioEndpoint -Status OK -ErrorAction SilentlyContinue "
        "| Select-Object -ExpandProperty FriendlyName | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        data = json.loads(proc.stdout.strip())
        if isinstance(data, str):
            return [data]
        if isinstance(data, list):
            return [str(x) for x in data if x]
        return None
    except (subprocess.TimeoutExpired, OSError, json.JSONDecodeError):
        return None


def collect_audio_devices() -> AudioDeviceInfo:
    """Enumerate audio input/output devices without recording or activating mic."""
    if platform.system() != "Windows":
        return AudioDeviceInfo(
            enumeration_status="unavailable",
            verification_status="manual_verification_required",
            warnings=["Audio endpoint enumeration is only supported on Windows."],
        )

    endpoints = _query_windows_audio_endpoints()
    if endpoints is None:
        return AudioDeviceInfo(
            enumeration_status="failed",
            verification_status="manual_verification_required",
            warnings=[
                "Could not enumerate Windows audio endpoints. "
                "Verify audio service is running and test mic/speakers manually."
            ],
        )

    capture: list[str] = []
    playback: list[str] = []
    for name in endpoints:
        lower = name.lower()
        if any(k in lower for k in ("microphone", "mic", "input", "headset mic", "line in")):
            capture.append(name)
        elif any(
            k in lower
            for k in ("speaker", "headphone", "headset", "output", "realtek", "audio", "hdmi")
        ):
            playback.append(name)

    warnings: list[str] = []
    if not capture:
        warnings.append("No active microphone/capture device detected.")
    if not playback:
        warnings.append("No active speaker/playback device detected.")

    status = "available" if (capture and playback) else ("partial" if (capture or playback) else "unavailable")

    return AudioDeviceInfo(
        capture_devices=capture,
        playback_devices=playback,
        default_capture_device=capture[0] if capture else None,
        default_playback_device=playback[0] if playback else None,
        enumeration_status=status,
        verification_status="manual_verification_required",
        warnings=warnings,
    )
