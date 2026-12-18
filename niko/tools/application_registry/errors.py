"""Exceptions for application registry, discovery, validation, and launching."""

from __future__ import annotations


class ApplicationError(Exception):
    """Base exception for application registry and launch errors."""

    def __init__(self, message: str, error_code: str = "APPLICATION_ERROR") -> None:
        super().__init__(message)
        self.error_code = error_code


class DuplicateApplicationError(ApplicationError):
    """Raised when registering a duplicate app_id."""


class AmbiguousApplicationAliasError(ApplicationError):
    """Raised when registering a conflicting application alias."""


class ExecutableValidationError(ApplicationError):
    """Raised when an executable target fails path or identity validation."""


class ApplicationLaunchError(ApplicationError):
    """Raised when approved process creation or activation fails."""
