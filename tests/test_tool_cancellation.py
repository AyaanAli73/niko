"""Tests for cancellation propagation, non-blocking emergency stop, and partial outcomes."""

from __future__ import annotations

import threading

from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResultStatus,
    ToolRequest,
    TrustedInputSource,
)
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry


def test_pre_cancelled_tool_request_and_independent_emergency_stop() -> None:
    reg = ToolRegistry()
    register_builtin_tools(reg, finalize=True)
    executor = ToolExecutor(reg)

    tok = threading.Event()
    tok.set()
    ctx = create_trusted_context(
        session_id="canc-1",
        input_source=TrustedInputSource.CLI_INTERACTIVE,
        cancellation_token=tok,
    )
    res = executor.execute(ToolRequest(tool_id="mouse.move", arguments={"x": 500, "y": 300}), ctx)
    assert res.status == ActionResultStatus.CANCELLED
    assert res.outcome == ActionOutcome.CANCELLED
    assert res.error_code == "CANCELLED"
    assert res.side_effect_possible is False

    # Emergency stop tool remains callable independently without acquiring exclusive input lock
    stop_ctx = create_trusted_context(session_id="canc-2", input_source=TrustedInputSource.CLI_INTERACTIVE)
    r_stop = executor.execute(ToolRequest(tool_id="automation.stop"), stop_ctx)
    assert r_stop.status == ActionResultStatus.OK
    assert stop_ctx.cancellation_token.is_set()
