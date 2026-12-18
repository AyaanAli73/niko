"""Strict typed argument schema validator and sensitive-field redactor."""

from __future__ import annotations

import math
from typing import Any

from jarvis_lite.tools.contracts import (
    FieldSchema,
    ObjectSchema,
    ToolRequest,
)
from jarvis_lite.tools.errors import ToolValidationError


def _validate_field(name: str, val: Any, fs: FieldSchema) -> Any:
    ft = fs.field_type
    if ft == "string":
        if not isinstance(val, str):
            raise ToolValidationError(
                f"Argument '{name}' must be a string, got {type(val).__name__}.",
                "INVALID_ARGUMENT",
            )
        if fs.min_length is not None and len(val) < fs.min_length:
            raise ToolValidationError(
                f"Argument '{name}' length ({len(val)}) is below minimum {fs.min_length}.",
                "INVALID_ARGUMENT",
            )
        if fs.max_length is not None and len(val) > fs.max_length:
            raise ToolValidationError(
                f"Argument '{name}' length ({len(val)}) exceeds maximum {fs.max_length} without silent truncation.",
                "INVALID_ARGUMENT",
            )
    elif ft == "integer":
        if isinstance(val, bool) or not isinstance(val, int):
            raise ToolValidationError(
                f"Argument '{name}' must be an integer (booleans rejected).",
                "INVALID_ARGUMENT",
            )
        if fs.min_value is not None and val < fs.min_value:
            raise ToolValidationError(
                f"Argument '{name}' ({val}) is below minimum {fs.min_value}.",
                "INVALID_ARGUMENT",
            )
        if fs.max_value is not None and val > fs.max_value:
            raise ToolValidationError(
                f"Argument '{name}' ({val}) exceeds maximum {fs.max_value}.",
                "INVALID_ARGUMENT",
            )
    elif ft == "number":
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ToolValidationError(
                f"Argument '{name}' must be a finite number (booleans/strings rejected).",
                "INVALID_ARGUMENT",
            )
        fval = float(val)
        if not math.isfinite(fval):
            raise ToolValidationError(
                f"Argument '{name}' cannot be NaN or Infinity.",
                "INVALID_ARGUMENT",
            )
        if fs.min_value is not None and fval < fs.min_value:
            raise ToolValidationError(
                f"Argument '{name}' ({fval}) is below minimum {fs.min_value}.",
                "INVALID_ARGUMENT",
            )
        if fs.max_value is not None and fval > fs.max_value:
            raise ToolValidationError(
                f"Argument '{name}' ({fval}) exceeds maximum {fs.max_value}.",
                "INVALID_ARGUMENT",
            )
    elif ft == "boolean":
        if not isinstance(val, bool):
            raise ToolValidationError(
                f"Argument '{name}' must be a boolean.",
                "INVALID_ARGUMENT",
            )
    elif ft == "object":
        if not isinstance(val, dict):
            raise ToolValidationError(
                f"Argument '{name}' must be an object.",
                "INVALID_ARGUMENT",
            )
        if fs.nested_properties:
            nested = ObjectSchema(properties=fs.nested_properties, additional_properties=False)
            return validate_arguments_against_schema(val, nested)
    else:
        raise ToolValidationError(f"Unsupported schema field type '{ft}'.", "INVALID_SCHEMA")

    if fs.enum_values is not None:
        normalized = val.lower() if isinstance(val, str) and all(isinstance(x, str) and x.islower() for x in fs.enum_values) else val
        if normalized not in fs.enum_values and val not in fs.enum_values:
            raise ToolValidationError(
                f"Argument '{name}' must be one of {list(fs.enum_values)}.",
                "INVALID_ARGUMENT",
            )
    return val


def validate_arguments_against_schema(
    arguments: dict[str, Any],
    schema: ObjectSchema,
    *,
    strict: bool = True,
) -> dict[str, Any]:
    """Validate an argument dictionary strictly against ObjectSchema."""
    if not isinstance(arguments, dict):
        raise ToolValidationError("Request 'arguments' must be an object.", "INVALID_SCHEMA")

    prop_map = schema.property_map()
    if strict and not schema.additional_properties:
        for key in arguments:
            if key not in prop_map:
                raise ToolValidationError(
                    f"Unknown argument '{key}' is not defined in tool schema.",
                    "UNKNOWN_ARGUMENT",
                )

    validated: dict[str, Any] = {}
    for prop_name, field_schema in prop_map.items():
        if prop_name in arguments and arguments[prop_name] is not None:
            validated[prop_name] = _validate_field(prop_name, arguments[prop_name], field_schema)
        elif field_schema.required:
            raise ToolValidationError(
                f"Missing required argument '{prop_name}'.",
                "MISSING_ARGUMENT",
            )
        elif field_schema.default is not None:
            validated[prop_name] = field_schema.default

    if not strict or schema.additional_properties:
        for k, v in arguments.items():
            if k not in validated:
                validated[k] = v
    return validated


def validate_tool_request(
    request: ToolRequest,
    schema: ObjectSchema,
    *,
    strict: bool = True,
) -> dict[str, Any]:
    """Validate request shape + arguments and return normalized validated argument dictionary."""
    if not isinstance(request, ToolRequest):
        raise ToolValidationError("Expected a ToolRequest instance.", "INVALID_REQUEST")
    if request.schema_version != 1:
        raise ToolValidationError(
            f"Unsupported ToolRequest schema_version '{request.schema_version}'.",
            "INVALID_SCHEMA",
        )
    if not request.tool_id or not isinstance(request.tool_id, str):
        raise ToolValidationError("Missing or empty 'tool_id'.", "INVALID_REQUEST")
    if request.requested_timeout_ms is not None and (
        isinstance(request.requested_timeout_ms, bool)
        or not isinstance(request.requested_timeout_ms, int)
        or request.requested_timeout_ms <= 0
    ):
        raise ToolValidationError(
            "'requested_timeout_ms' must be a positive integer.",
            "INVALID_ARGUMENT",
        )
    return validate_arguments_against_schema(request.arguments, schema, strict=strict)


def redact_sensitive_arguments(schema: ObjectSchema, arguments: dict[str, Any]) -> dict[str, Any]:
    """Produce a safe copy of arguments suitable for logs and diagnostics."""
    sensitive = schema.sensitive_fields()
    out: dict[str, Any] = {}
    for k, v in arguments.items():
        if k in sensitive:
            out[k] = f"<REDACTED len={len(str(v))}>"
        else:
            out[k] = v
    return out
