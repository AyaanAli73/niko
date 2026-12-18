"""Structured configuration exception hierarchy and validation issue types."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class ValidationIssue:
    """Single configuration validation error or advisory warning."""

    code: str
    key: str
    message: str
    expected: str
    received: str
    remediation: str
    severity: str = "error"  # "error" or "warning"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ConfigurationError(Exception):
    """Base exception for all configuration failures."""


class ConfigurationNotFoundError(ConfigurationError):
    """Raised when a required configuration file is missing."""


class ConfigurationParseError(ConfigurationError):
    """Raised when TOML syntax parsing fails."""


class UnsupportedSchemaError(ConfigurationError):
    """Raised when schema_version is missing or unsupported."""


class ConfigurationPathError(ConfigurationError):
    """Raised when a configured path violates safety or resolution rules."""


class ConfigurationSecurityError(ConfigurationError):
    """Raised when configuration attempts to enable forbidden unsafe behavior."""


class ConfigurationValidationError(ConfigurationError):
    """Raised when one or more configuration validation errors occur."""

    def __init__(self, issues: list[ValidationIssue]) -> None:
        self.issues = issues
        summary = "; ".join(f"{i.key}: {i.message}" for i in issues[:5])
        if len(issues) > 5:
            summary += f" (+{len(issues) - 5} more)"
        super().__init__(summary or "Configuration validation failed.")
