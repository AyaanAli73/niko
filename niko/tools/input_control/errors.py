"""Exceptions for input validation, target guard, shortcut policy, and cleanup."""

from __future__ import annotations


class InputControlError(Exception):
    """Base exception for keyboard and mouse automation errors."""

    def __init__(self, message: str, error_code: str = "INPUT_CONTROL_ERROR") -> None:
        super().__init__(message)
        self.error_code = error_code


class InputValidationError(InputControlError):
    """Raised when coordinates, keys, shortcuts, or text payloads fail validation."""


class InputTargetError(InputControlError):
    """Raised when a target window is missing, protected, terminal, or changed."""


class InputCleanupError(InputControlError):
    """Raised when owned pressed keys or mouse buttons cannot be released."""
