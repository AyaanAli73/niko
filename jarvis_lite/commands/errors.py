"""Exceptions for command registration, normalization, parsing, and validation."""

from __future__ import annotations


class CommandError(Exception):
    """Base exception for command processing errors."""


class DuplicateCommandError(CommandError):
    """Raised when registering a duplicate command_id."""


class AmbiguousAliasError(CommandError):
    """Raised when registering a conflicting alias."""


class CommandInputError(CommandError):
    """Raised when raw user input fails validation (length, control chars, quotes)."""

    def __init__(self, message: str, error_code: str = "INVALID_INPUT") -> None:
        super().__init__(message)
        self.error_code = error_code


class CommandValidationError(CommandError):
    """Raised when a routed command fails pre-execution validation."""

    def __init__(self, message: str, error_code: str = "VALIDATION_ERROR") -> None:
        super().__init__(message)
        self.error_code = error_code
