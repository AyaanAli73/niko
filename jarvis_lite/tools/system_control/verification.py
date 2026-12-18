"""Mandatory read-back verification helpers for audio volume, mute, and brightness."""

from __future__ import annotations

from jarvis_lite.tools.system_control.models import (
    SystemControlStatus,
    SystemVerificationLevel,
)


def scalar_to_percent(scalar: float) -> int | float:
    """Convert Core Audio scalar (0.0..1.0) to rounded percentage (exact int when integral)."""
    pct = round(max(0.0, min(1.0, float(scalar))) * 100.0, 1)
    return int(pct) if pct.is_integer() else pct


def percent_to_scalar(percent: int | float) -> float:
    return round(max(0.0, min(1.0, float(percent) / 100.0)), 4)


def verify_percentage_readback(
    requested: int | float,
    observed: int | float,
    *,
    tolerance_percent: float = 1.0,
) -> tuple[SystemControlStatus, SystemVerificationLevel, str | None]:
    """Compare requested vs observed endpoint percentage without relaxing tolerance."""
    diff = abs(float(observed) - float(requested))
    if diff <= 0.1:
        return (
            SystemControlStatus.SUCCESS_VERIFIED,
            SystemVerificationLevel.STATE_READBACK_VERIFIED,
            None,
        )
    if diff <= float(tolerance_percent):
        return (
            SystemControlStatus.ADJUSTED_VALUE_VERIFIED,
            SystemVerificationLevel.ADJUSTED_STATE_VERIFIED,
            f"Endpoint quantized requested {requested}% to {observed}%.",
        )
    return (
        SystemControlStatus.ACTION_REQUESTED_UNVERIFIED,
        SystemVerificationLevel.UNVERIFIED,
        f"Requested {requested}%, but endpoint read-back reported {observed}% (beyond +/-{tolerance_percent}% tolerance).",
    )


def verify_mute_readback(
    requested_mute: bool,
    observed_mute: bool,
) -> tuple[SystemControlStatus, SystemVerificationLevel, str | None]:
    if bool(observed_mute) == bool(requested_mute):
        return (
            SystemControlStatus.SUCCESS_VERIFIED,
            SystemVerificationLevel.STATE_READBACK_VERIFIED,
            None,
        )
    return (
        SystemControlStatus.ACTION_REQUESTED_UNVERIFIED,
        SystemVerificationLevel.UNVERIFIED,
        f"Requested mute={requested_mute}, but endpoint read-back reported mute={observed_mute}.",
    )
