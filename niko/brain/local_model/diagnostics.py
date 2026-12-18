"""Privacy-safe local AI operational logging and read-only diagnostic snapshots."""

from __future__ import annotations

import logging
from typing import Any


def log_model_event(
    logger: logging.Logger | None,
    *,
    event: str,
    request_id: str = "",
    model_id: str = "",
    runtime_version: str = "",
    state: str = "",
    duration_ms: float | None = None,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    error_code: str | None = None,
) -> None:
    """Log strictly operational metadata — never prompts, generated text, or credentials."""
    if logger is None:
        return
    logger.info(
        "local_model event=%s request_id=%s model=%s runtime=%s state=%s duration_ms=%s pt=%s ct=%s error=%s",
        event,
        request_id or "none",
        model_id or "none",
        runtime_version or "none",
        state or "none",
        f"{duration_ms:.2f}" if duration_ms is not None else "none",
        prompt_tokens if prompt_tokens is not None else "none",
        completion_tokens if completion_tokens is not None else "none",
        error_code or "none",
    )


def format_status_flags(
    *,
    enabled: bool,
    assets_verified: bool,
    runtime_compatible: bool,
    server_ready: bool,
    operationally_verified: bool,
) -> dict[str, Any]:
    """Separate IMPLEMENTED, CONFIGURED, AVAILABLE, READY, and OPERATIONALLY_VERIFIED clearly."""
    return {
        "IMPLEMENTED": True,
        "CONFIGURED": bool(enabled),
        "AVAILABLE": bool(assets_verified and runtime_compatible),
        "READY": bool(server_ready),
        "OPERATIONALLY_VERIFIED": bool(operationally_verified),
    }
