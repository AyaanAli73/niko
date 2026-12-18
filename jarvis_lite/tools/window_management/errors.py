"""Exceptions for window discovery, validation, positioning, and confirmation."""

from __future__ import annotations


class WindowError(Exception):
    """Base exception for window management failures."""

    def __init__(self, message: str, error_code: str = "WINDOW_ERROR") -> None:
        super().__init__(message)
        self.error_code = error_code


class WindowValidationError(WindowError):
    """Raised when a target window is protected, stale, or fails identity validation."""


class WindowConfirmationError(WindowError):
    """Raised when close confirmation is missing, expired, or invalid."""
