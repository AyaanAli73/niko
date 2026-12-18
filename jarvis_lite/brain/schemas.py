"""Structured JSON ToolRequest parsing and independent ToolRegistry validation helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.availability import ToolAvailabilityStatus, evaluate_tool_availability
from jarvis_lite.tools.contracts import (
    ToolDefinition,
    ToolRequest,
    parse_tool_request_json,
)
from jarvis_lite.tools.errors import ToolError, ToolRequestParseError, ToolValidationError
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.schemas import validate_tool_request


@dataclass(frozen=True)
class ProposalValidationResult:
    valid: bool
    tool_definition: ToolDefinition | None = None
    validated_arguments: dict[str, Any] | None = None
    availability: ToolAvailabilityStatus | None = None
    feature_available: bool = True
    error_code: str | None = None
    message: str = ""


def validate_tool_proposal(
    tool_id: str,
    arguments: dict[str, Any],
    *,
    tool_registry: ToolRegistry,
    config: JarvisConfig | None = None,
    dry_run: bool = False,
) -> ProposalValidationResult:
    """Validate proposed tool ID and typed arguments independently against ToolRegistry."""
    if not isinstance(tool_id, str) or not tool_id.strip():
        return ProposalValidationResult(
            valid=False,
            error_code="INVALID_REQUEST",
            message="Missing or empty tool_id.",
        )

    defn = tool_registry.get(tool_id)
    if defn is None:
        return ProposalValidationResult(
            valid=False,
            error_code="TOOL_NOT_FOUND",
            message=f"Unknown tool identifier '{tool_id}'.",
        )

    req = ToolRequest(
        tool_id=defn.tool_id,
        arguments=dict(arguments),
        dry_run=dry_run,
    )
    strict_args = config.tools.strict_argument_validation if (config is not None and hasattr(config, "tools")) else True
    try:
        validated_args = validate_tool_request(req, defn.input_schema, strict=strict_args)
    except (ToolValidationError, ToolError) as exc:
        return ProposalValidationResult(
            valid=False,
            tool_definition=defn,
            error_code=exc.error_code,
            message=str(exc),
        )

    avail = evaluate_tool_availability(defn, config)
    feature_ok = avail.operational or (dry_run and avail.state_label == "DISABLED" and defn.supports_dry_run)
    if not feature_ok:
        return ProposalValidationResult(
            valid=False,
            tool_definition=defn,
            validated_arguments=validated_args,
            availability=avail,
            feature_available=False,
            error_code=avail.error_code or "CAPABILITY_UNAVAILABLE",
            message=avail.reason,
        )

    return ProposalValidationResult(
        valid=True,
        tool_definition=defn,
        validated_arguments=validated_args,
        availability=avail,
        feature_available=True,
    )


def validate_structured_json_payload(
    raw_json_or_dict: str | dict[str, Any],
    *,
    tool_registry: ToolRegistry,
    config: JarvisConfig | None = None,
) -> ProposalValidationResult:
    """Parse strict JSON tool request (blocking unknown tools, duplicate keys, extra args, forged keys)."""
    try:
        if isinstance(raw_json_or_dict, str):
            req = parse_tool_request_json(raw_json_or_dict)
        elif isinstance(raw_json_or_dict, dict):
            import json

            req = parse_tool_request_json(json.dumps(raw_json_or_dict, allow_nan=False))
        else:
            return ProposalValidationResult(
                valid=False,
                error_code="INVALID_REQUEST",
                message="Structured tool request must be JSON string or object.",
            )
    except ToolRequestParseError as exc:
        return ProposalValidationResult(
            valid=False,
            error_code=exc.error_code,
            message=str(exc),
        )

    return validate_tool_proposal(
        req.tool_id,
        req.arguments,
        tool_registry=tool_registry,
        config=config,
        dry_run=req.dry_run,
    )
