"""Unit tests for volume/brightness validation, quantization, and read-back verification."""

from __future__ import annotations

import math

import pytest

from jarvis_lite.tools.system_control.errors import SystemValidationError
from jarvis_lite.tools.system_control.models import (
    SystemControlStatus,
    SystemVerificationLevel,
)
from jarvis_lite.tools.system_control.validation import (
    validate_brightness_percent,
    validate_step_percent,
    validate_volume_percent,
)
from jarvis_lite.tools.system_control.verification import (
    percent_to_scalar,
    scalar_to_percent,
    verify_mute_readback,
    verify_percentage_readback,
)


def test_volume_validation_accepts_bounds_and_decimals() -> None:
    assert validate_volume_percent(0) == 0
    assert validate_volume_percent(100) == 100
    assert validate_volume_percent(42.5) == 42.5
    assert validate_volume_percent("40%") == 40


@pytest.mark.parametrize("bad", [-1, -10, 101, 150, True, False, None, math.nan, math.inf, "NaN", "inf", "abc", ""])
def test_volume_validation_rejects_invalid_values(bad) -> None:
    with pytest.raises(SystemValidationError):
        validate_volume_percent(bad)


def test_step_and_brightness_safety_validation() -> None:
    assert validate_step_percent(None, default_step=10) == 10
    with pytest.raises(SystemValidationError):
        validate_step_percent(0)
    with pytest.raises(SystemValidationError):
        validate_brightness_percent(5, min_percent=10, max_percent=100)
    assert validate_brightness_percent(10, min_percent=10, max_percent=100) == 10


def test_scalar_conversion_and_readback_verification() -> None:
    assert scalar_to_percent(0.4) == 40
    assert percent_to_scalar(40) == 0.4

    st_exact, lvl_exact, _ = verify_percentage_readback(40, 40)
    assert st_exact == SystemControlStatus.SUCCESS_VERIFIED
    assert lvl_exact == SystemVerificationLevel.STATE_READBACK_VERIFIED

    st_quant, lvl_quant, _ = verify_percentage_readback(40, 41, tolerance_percent=1.0)
    assert st_quant == SystemControlStatus.ADJUSTED_VALUE_VERIFIED
    assert lvl_quant == SystemVerificationLevel.ADJUSTED_STATE_VERIFIED

    st_bad, lvl_bad, _ = verify_percentage_readback(40, 55, tolerance_percent=1.0)
    assert st_bad == SystemControlStatus.ACTION_REQUESTED_UNVERIFIED
    assert lvl_bad == SystemVerificationLevel.UNVERIFIED

    st_m, _lvl_m, _ = verify_mute_readback(True, True)
    assert st_m == SystemControlStatus.SUCCESS_VERIFIED
    st_mb, _lvl_mb, _ = verify_mute_readback(True, False)
    assert st_mb == SystemControlStatus.ACTION_REQUESTED_UNVERIFIED
