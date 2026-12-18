"""Unit tests for ToolPermissionService and ToolConfirmationCoordinator."""

from __future__ import annotations

import pytest

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.loader import build_config_from_dict
from jarvis_lite.tools.confirmation import ToolConfirmationCoordinator
from jarvis_lite.tools.contracts import (
    DEFAULT_ACTION_RESULT_SCHEMA,
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    CapabilityRequirement,
    ConfirmationPolicy,
    ObjectSchema,
    TimeoutPolicy,
    ToolCategory,
    ToolDefinition,
    ToolRiskLevel,
    TrustedInputSource,
    VerificationPolicy,
)
from jarvis_lite.tools.errors import ToolPermissionError
from jarvis_lite.tools.permissions import ToolPermissionService


def _defn(*, risk=ToolRiskLevel.REVERSIBLE, perms=("audio.modify",), confirm=False) -> ToolDefinition:
    return ToolDefinition(
        tool_id="demo.act",
        display_name="Demo",
        description="Demo action.",
        category=ToolCategory.AUDIO,
        input_schema=ObjectSchema(),
        result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
        handler=lambda r, c: ActionResult("demo.act", ActionResultStatus.OK, ActionOutcome.VERIFIED, "ok"),
        risk_level=risk,
        required_permissions=perms,
        required_capabilities=CapabilityRequirement(windows_only=False),
        timeout_policy=TimeoutPolicy(3.0, 5.0),
        verification_policy=VerificationPolicy("SYSTEM_OBSERVATION", "ok"),
        confirmation_policy=ConfirmationPolicy(always_required=confirm, scope="demo"),
    )


def test_unknown_permissions_restricted_risk_and_ai_provenance() -> None:
    svc = ToolPermissionService()
    cfg = build_config_from_dict(get_default_config_dict())

    d_unk = svc.evaluate(_defn(perms=("shell.arbitrary",)), config=cfg, input_source=TrustedInputSource.CLI_INTERACTIVE)
    assert d_unk.allowed is False
    assert d_unk.reason_code == "PERMISSION_DENIED"

    d_res = svc.evaluate(_defn(risk=ToolRiskLevel.RESTRICTED), config=cfg, input_source=TrustedInputSource.CLI_INTERACTIVE)
    assert d_res.allowed is False

    # AI caller cannot execute DISRUPTIVE tool cleanly without explicit confirmation
    d_ai = svc.evaluate(_defn(risk=ToolRiskLevel.DISRUPTIVE, confirm=True), config=cfg, input_source=TrustedInputSource.LOCAL_AI)
    assert d_ai.allowed is False
    assert d_ai.reason_code == "CONFIRMATION_REQUIRED"


def test_confirmation_binding_arguments_target_expiry_replay_and_cross_session() -> None:
    now = [50.0]
    coord = ToolConfirmationCoordinator(ttl_seconds=10.0, clock_fn=lambda: now[0])
    ch = coord.issue(session_id="s1", tool_id="windows.close", arguments={"window_id": "W1"}, target_identity="hwnd:100")

    # Wrong arguments
    with pytest.raises(ToolPermissionError):
        coord.verify_and_consume(
            confirmation_id=ch.confirmation_id,
            session_id="s1",
            tool_id="windows.close",
            arguments={"window_id": "W2"},
            target_identity="hwnd:100",
        )

    # Wrong target identity
    with pytest.raises(ToolPermissionError) as exc_tgt:
        coord.verify_and_consume(
            confirmation_id=ch.confirmation_id,
            session_id="s1",
            tool_id="windows.close",
            arguments={"window_id": "W1"},
            target_identity="hwnd:999",
        )
    assert exc_tgt.value.error_code == "TARGET_CHANGED"

    # Cross session
    with pytest.raises(ToolPermissionError):
        coord.verify_and_consume(
            confirmation_id=ch.confirmation_id,
            session_id="s2",
            tool_id="windows.close",
            arguments={"window_id": "W1"},
            target_identity="hwnd:100",
        )

    # Valid once, then replay rejected
    coord.verify_and_consume(
        confirmation_id=ch.confirmation_id,
        session_id="s1",
        tool_id="windows.close",
        arguments={"window_id": "W1"},
        target_identity="hwnd:100",
    )
    with pytest.raises(ToolPermissionError):
        coord.verify_and_consume(
            confirmation_id=ch.confirmation_id,
            session_id="s1",
            tool_id="windows.close",
            arguments={"window_id": "W1"},
            target_identity="hwnd:100",
        )

    # Expiry
    ch2 = coord.issue(session_id="s1", tool_id="windows.close", arguments={"window_id": "W1"}, target_identity="hwnd:100")
    now[0] = 75.0
    with pytest.raises(ToolPermissionError) as exc_exp:
        coord.verify_and_consume(
            confirmation_id=ch2.confirmation_id,
            session_id="s1",
            tool_id="windows.close",
            arguments={"window_id": "W1"},
            target_identity="hwnd:100",
        )
    assert exc_exp.value.error_code == "CONFIRMATION_EXPIRED"
