"""Strict executable path and launch-argument validation."""

from __future__ import annotations

import os
from pathlib import Path

from jarvis_lite.tools.application_registry.errors import ExecutableValidationError
from jarvis_lite.tools.application_registry.models import ApplicationDefinition

FORBIDDEN_EXTENSIONS = frozenset({".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".msi", ".wsf", ".hta"})
FORBIDDEN_ARG_PATTERNS = ("&&", "||", ";", "|", ">", "<", "`", "$(", "--remote-debugging")


def validate_executable_target(
    raw_path: str,
    definition: ApplicationDefinition,
    *,
    cwd: Path | None = None,
) -> Path:
    """Validate that raw_path is a safe, absolute, existing .exe matching definition."""
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ExecutableValidationError("Executable path is empty.", "EMPTY_TARGET")

    cleaned = raw_path.strip()
    if cleaned.startswith("\\\\") or cleaned.startswith("//"):
        raise ExecutableValidationError(
            "Uncertain or network UNC paths are not permitted.",
            "UNAPPROVED_NETWORK_PATH",
        )

    if "://" in cleaned:
        raise ExecutableValidationError(
            "URL schemes are not valid executable targets.",
            "INVALID_TARGET_SCHEME",
        )

    candidate = Path(cleaned)
    if not candidate.is_absolute():
        raise ExecutableValidationError(
            f"Executable path must be absolute: '{raw_path}'.",
            "RELATIVE_PATH_REJECTED",
        )

    ext = candidate.suffix.lower()
    if ext in FORBIDDEN_EXTENSIONS or ext != ".exe":
        raise ExecutableValidationError(
            f"Unsupported or prohibited executable extension '{ext or 'none'}'.",
            "UNSUPPORTED_EXTENSION",
        )

    if not candidate.exists():
        raise ExecutableValidationError(
            f"Executable does not exist: '{candidate.name}'.",
            "MISSING_EXECUTABLE",
        )

    if candidate.is_dir():
        raise ExecutableValidationError(
            "Target path points to a directory rather than an executable.",
            "DIRECTORY_TARGET_REJECTED",
        )

    if not candidate.is_file():
        raise ExecutableValidationError(
            "Target path is not a regular file.",
            "NOT_A_FILE",
        )

    resolved = candidate.resolve()
    current_dir = (cwd or Path.cwd()).resolve()
    try:
        resolved.relative_to(current_dir)
        # Reject executables dropped inside current working directory
        raise ExecutableValidationError(
            "Executables inside the current working directory are rejected.",
            "CWD_EXECUTABLE_REJECTED",
        )
    except ValueError:
        pass

    expected_names = {n.lower() for n in definition.expected_executable_names}
    if expected_names and resolved.name.lower() not in expected_names:
        raise ExecutableValidationError(
            f"Executable filename '{resolved.name}' does not match expected names {definition.expected_executable_names}.",
            "IDENTITY_MISMATCH",
        )

    return resolved


def validate_fixed_arguments(args: tuple[str, ...]) -> tuple[str, ...]:
    """Validate that fixed definition arguments contain no shell operators."""
    for arg in args:
        lower = arg.lower()
        for bad in FORBIDDEN_ARG_PATTERNS:
            if bad in lower:
                raise ExecutableValidationError(
                    f"Prohibited argument pattern '{bad}' detected.",
                    "UNAPPROVED_ARGUMENTS",
                )
    return args


def is_safe_env_expanded_path(template: str) -> str | None:
    """Expand Windows environment variables; return None if unresolved %VAR% remains."""
    expanded = os.path.expandvars(template)
    if "%" in expanded:
        return None
    return expanded
