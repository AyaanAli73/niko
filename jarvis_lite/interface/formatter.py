"""Response formatting and JSON serialization for the terminal interface."""

from __future__ import annotations

import json
import math
from typing import Any

from jarvis_lite.commands.models import CommandResult, CommandResultStatus


def _sanitize_json_numbers(obj: Any) -> Any:
    """Replace non-finite floats (NaN, Inf) with None for strict JSON compliance."""
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if isinstance(obj, dict):
        return {k: _sanitize_json_numbers(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_json_numbers(v) for v in obj]
    return obj


def format_result_json(result: CommandResult) -> str:
    """Serialize a CommandResult into a strict JSON string."""
    envelope = _sanitize_json_numbers(result.to_json_envelope())
    return json.dumps(envelope, indent=2, ensure_ascii=False)


def format_result_text(result: CommandResult, *, use_color: bool = False) -> str:
    """Format a CommandResult for terminal display."""
    prefix = "JARVIS > "
    if use_color:
        color_code = {
            CommandResultStatus.SUCCESS: "\033[92m",
            CommandResultStatus.WARNING: "\033[93m",
            CommandResultStatus.NOT_IMPLEMENTED: "\033[96m",
        }.get(result.status, "\033[91m")
        prefix = f"{color_code}JARVIS >\033[0m "

    lines = [f"{prefix}{result.message}"]
    if result.warnings:
        for w in result.warnings:
            lines.append(f"  [WARNING] {w}")
    return "\n".join(lines)
