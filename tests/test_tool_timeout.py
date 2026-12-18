"""Tests for bounded monotonic timeouts and deadline expiration."""

from __future__ import annotations

from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import (
    DEFAULT_ACTION_RESULT_SCHEMA,
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    CapabilityRequirement,
    ObjectSchema,
    TimeoutPolicy,
    ToolCategory,
    ToolDefinition,
    ToolRequest,
    ToolRiskLevel,
    VerificationPolicy,
)
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry


def test_deadline_bounded_by_hard_max_and_timeout_triggers_cleanly() -> None:
    # Monotonic fake clock jumps past deadline right after validation before handler call
    ticks = [0.0, 0.0, 100.0, 100.0]
    idx = [0]

    def fake_clock() -> float:
        i = min(idx[0], len(ticks) - 1)
        val = ticks[i]
        idx[0] += 1
        return val

    called = []
    reg = ToolRegistry()
    reg.register(
        ToolDefinition(
            tool_id="demo.timed",
            display_name="Timed",
            description="Timed op.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=ObjectSchema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=lambda r, c: (called.append(1), ActionResult("demo.timed", ActionResultStatus.OK, ActionOutcome.VERIFIED, "ok"))[1],
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("system.read",),
            required_capabilities=CapabilityRequirement(windows_only=False),
            timeout_policy=TimeoutPolicy(1.0, 2.0),
            verification_policy=VerificationPolicy("SYSTEM_OBSERVATION", "ok"),
        )
    )
    reg.finalize()

    ex = ToolExecutor(reg, clock_fn=fake_clock)
    ctx = create_trusted_context(session_id="t1")
    res = ex.execute(ToolRequest(tool_id="demo.timed", requested_timeout_ms=999999), ctx)
    assert res.status == ActionResultStatus.FAILED
    assert res.outcome == ActionOutcome.TIMEOUT
    assert res.error_code == "TIMEOUT"
    assert called == []
