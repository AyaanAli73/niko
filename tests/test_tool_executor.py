"""Unit tests for centralized ToolExecutor orchestration, locks, and error isolation."""

from __future__ import annotations

import threading

from jarvis_lite.core.resource_budget import AdmissionDecision
from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import (
    DEFAULT_ACTION_RESULT_SCHEMA,
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    CapabilityRequirement,
    ObjectSchema,
    ResourceRequirements,
    TimeoutPolicy,
    ToolCategory,
    ToolDefinition,
    ToolRequest,
    ToolRiskLevel,
    TrustedInputSource,
    VerificationPolicy,
)
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry


def _make_exec_with_tool(tool_id: str, handler, *, dry_run: bool = True, risk=ToolRiskLevel.REVERSIBLE, start_proc: bool = False):
    reg = ToolRegistry()
    reg.register(
        ToolDefinition(
            tool_id=tool_id,
            display_name="Test Tool",
            description="Test tool.",
            category=ToolCategory.APPLICATION,
            input_schema=ObjectSchema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handler,
            risk_level=risk,
            required_permissions=("applications.launch",),
            required_capabilities=CapabilityRequirement(windows_only=False),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("PROCESS_IDENTITY", "Done"),
            supports_dry_run=dry_run,
            resource_requirements=ResourceRequirements(requires_exclusive_input=True, starts_external_process=start_proc),
        )
    )
    reg.finalize()
    return ToolExecutor(reg)


def test_executor_exception_isolation_and_unsupported_dry_run() -> None:
    def _boom(_req, _ctx):
        raise RuntimeError("boom")

    ex = _make_exec_with_tool("demo.boom", _boom, dry_run=False)
    ctx = create_trusted_context(session_id="s1", input_source=TrustedInputSource.CLI_INTERACTIVE)

    r_dry = ex.plan_dry_run(ToolRequest(tool_id="demo.boom"), ctx)
    assert r_dry.status == ActionResultStatus.FAILED
    assert r_dry.error_code == "CAPABILITY_UNAVAILABLE"

    r_err = ex.execute(ToolRequest(tool_id="demo.boom"), ctx)
    assert r_err.status == ActionResultStatus.FAILED
    assert r_err.error_code == "INTERNAL_ERROR"


def test_executor_lock_busy_and_resource_admission_rejection() -> None:
    entered = threading.Event()
    release = threading.Event()

    def _slow(_req, _ctx):
        entered.set()
        release.wait(timeout=2.0)
        return ActionResult("demo.slow", ActionResultStatus.OK, ActionOutcome.VERIFIED, "done")

    ex = _make_exec_with_tool("demo.slow", _slow)
    ctx1 = create_trusted_context(session_id="s1")
    ctx2 = create_trusted_context(session_id="s2")

    out1 = []
    t = threading.Thread(target=lambda: out1.append(ex.execute(ToolRequest(tool_id="demo.slow"), ctx1)))
    t.start()
    assert entered.wait(timeout=1.5)

    r_busy = ex.execute(ToolRequest(tool_id="demo.slow"), ctx2)
    assert r_busy.status == ActionResultStatus.FAILED
    assert r_busy.error_code == "EXECUTION_BUSY"

    release.set()
    t.join(timeout=2.0)
    assert out1 and out1[0].status == ActionResultStatus.OK

    # Resource admission REJECTED
    class _RejectRM:
        def evaluate_operation(self, op, *, estimated_ram_mb=None, snapshot=None, **_kw):
            return AdmissionDecision(decision="REJECTED", operation=op, reasons=["Low memory test"])

    ex_proc = _make_exec_with_tool("demo.proc", lambda r, c: ActionResult("demo.proc", ActionResultStatus.OK, ActionOutcome.VERIFIED, "ok"), start_proc=True)
    ctx_rm = create_trusted_context(session_id="s3")
    ctx_rm.resource_manager = _RejectRM()  # type: ignore[assignment]
    r_rm = ex_proc.execute(ToolRequest(tool_id="demo.proc"), ctx_rm)
    assert r_rm.error_code == "RESOURCE_INSUFFICIENT"
