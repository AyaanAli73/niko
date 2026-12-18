"""Structured exception hierarchy for Windows system controls."""

from __future__ import annotations


class SystemControlError(Exception):
    """Base error for system control failures."""

    def __init__(self, message: str, error_code: str = "SYSTEM_CONTROL_ERROR") -> None:
        super().__init__(message)
        self.error_code = error_code


class SystemValidationError(SystemControlError):
    """Raised when requested volume, brightness, step, or target arguments are invalid."""


class SystemDeviceError(SystemControlError):
    """Raised when an audio, display, or media target device is unavailable or changed."""


class SystemPermissionError(SystemControlError):
    """Raised when an operation is blocked by disabled configuration or permission policy."""


class SystemConfirmationError(SystemControlError):
    """Raised when required single-use confirmation is missing, expired, or invalid."""
