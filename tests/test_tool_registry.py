"""Unit tests for ToolRegistry contracts, finalization, lookup, and filtering."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.contracts import (
    DEFAULT_ACTION_RESULT_SCHEMA,
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    CapabilityRequirement,
    FieldSchema,
    FieldSchemaProperty,
    ObjectSchema,
    TimeoutPolicy,
    ToolCategory,
    ToolDefinition,
    ToolRiskLevel,
    VerificationPolicy,
)
from jarvis_lite.tools.errors import ToolRegistryError
from jarvis_lite.tools.registry import ToolRegistry


def _sample_def(tool_id: str = "demo.ping", *, alias: tuple[str, ...] = ()) -> ToolDefinition:
    return ToolDefinition(
        tool_id=tool_id,
        display_name="Demo Ping",
        description="Safe read-only ping tool.",
        category=ToolCategory.DIAGNOSTICS,
        input_schema=ObjectSchema(
            properties=(FieldSchemaProperty("name", FieldSchema("string", default="ok")),)
        ),
        result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
        handler=lambda req, ctx: ActionResult(
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message="pong",
        ),
        risk_level=ToolRiskLevel.READ_ONLY,
        required_permissions=("diagnostics.read",),
        required_capabilities=CapabilityRequirement(windows_only=False),
        timeout_policy=TimeoutPolicy(2.0, 5.0),
        verification_policy=VerificationPolicy("SYSTEM_OBSERVATION", "Ping observed"),
        legacy_aliases=alias,
    )


def test_registry_register_duplicate_invalid_and_finalize() -> None:
    reg = ToolRegistry()
    reg.register(_sample_def("demo.ping", alias=("legacy.ping",)))
    assert reg.contains("demo.ping")
    assert reg.contains("legacy.ping")
    assert reg.get("legacy.ping").tool_id == "demo.ping"  # type: ignore[union-attr]

    with pytest.raises(ToolRegistryError):
        reg.register(_sample_def("demo.ping"))

    with pytest.raises(ToolRegistryError):
        reg.register(_sample_def("Invalid Tool ID"))

    reg.finalize()
    assert reg.is_finalized is True
    with pytest.raises(ToolRegistryError) as exc_fin:
        reg.register(_sample_def("demo.other"))
    assert exc_fin.value.error_code == "PERMISSION_DENIED"


def test_builtin_catalog_valid_categories_and_no_handler_invocation_on_inspect() -> None:
    reg = ToolRegistry()
    called = []
    defn = _sample_def("demo.spy")
    spy_defn = ToolDefinition(
        **{
            **defn.__dict__,
            "handler": lambda req, ctx: (called.append(1), defn.handler(req, ctx))[1],
        }
    )
    reg.register(spy_defn)
    register_builtin_tools(reg, finalize=True)

    assert len(reg.validate_registry()) == 0
    assert reg.describe("demo.spy") is not None
    assert reg.list_by_category(ToolCategory.AUDIO)
    assert called == []
