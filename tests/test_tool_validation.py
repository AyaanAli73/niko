"""Parameterized argument schema validation & redaction tests (Section 67)."""

from __future__ import annotations

import math

import pytest

from jarvis_lite.tools.contracts import (
    FieldSchema,
    FieldSchemaProperty,
    ObjectSchema,
    ToolRequest,
)
from jarvis_lite.tools.errors import ToolValidationError
from jarvis_lite.tools.schemas import (
    redact_sensitive_arguments,
    validate_arguments_against_schema,
    validate_tool_request,
)


def _vol_schema() -> ObjectSchema:
    return ObjectSchema(
        properties=(
            FieldSchemaProperty("percent", FieldSchema("number", required=True, min_value=0, max_value=100)),
        )
    )


@pytest.mark.parametrize("bad_val", [-1, 101, True, False, "40", math.nan, math.inf])
def test_schema_rejects_invalid_numeric_types_and_bounds(bad_val) -> None:
    with pytest.raises(ToolValidationError):
        validate_arguments_against_schema({"percent": bad_val}, _vol_schema())


def test_schema_rejects_missing_unknown_and_enum_mismatch() -> None:
    with pytest.raises(ToolValidationError) as exc_miss:
        validate_arguments_against_schema({}, _vol_schema())
    assert exc_miss.value.error_code == "MISSING_ARGUMENT"

    with pytest.raises(ToolValidationError) as exc_unk:
        validate_arguments_against_schema({"percent": 40, "unexpected": 1}, _vol_schema())
    assert exc_unk.value.error_code == "UNKNOWN_ARGUMENT"

    enum_schema = ObjectSchema(
        properties=(FieldSchemaProperty("direction", FieldSchema("string", required=True, enum_values=("up", "down"))),)
    )
    with pytest.raises(ToolValidationError):
        validate_arguments_against_schema({"direction": "diagonal"}, enum_schema)


def test_sensitive_argument_redaction() -> None:
    txt_schema = ObjectSchema(
        properties=(
            FieldSchemaProperty("target", FieldSchema("string", required=True)),
            FieldSchemaProperty("text", FieldSchema("string", required=True, sensitive=True, max_length=500)),
        )
    )
    req = ToolRequest(tool_id="keyboard.type_text", arguments={"target": "notepad", "text": "TopSecret99"})
    validated = validate_tool_request(req, txt_schema)
    assert validated["text"] == "TopSecret99"

    redacted = redact_sensitive_arguments(txt_schema, validated)
    assert redacted["target"] == "notepad"
    assert "TopSecret99" not in str(redacted)
    assert "REDACTED" in redacted["text"]
