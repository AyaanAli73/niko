"""Mandatory security & confirmation unit tests for restricted power actions (Section 75)."""

from __future__ import annotations

import threading

from jarvis_lite.tools.power import PowerToolService
from jarvis_lite.tools.system_control.models import (
    SystemControlOperation,
    SystemControlRequest,
    SystemControlStatus,
)
from jarvis_lite.tools.system_control.power_controller import PowerController
from jarvis_lite.tools.system_control.power_policy import PowerConfirmationManager


class _RecordingPowerBackend:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def get_system_power_status(self):
        return None

    def execute_power_transition(self, action: str) -> tuple[bool, str]:
        self.calls.append(action)
        return True, f"Requested {action}."


def test_power_operations_disabled_by_default_and_dry_run_safe() -> None:
    bk = _RecordingPowerBackend()
    svc = PowerToolService(power_backend=bk)

    for fn in (svc.shutdown, svc.restart, svc.sleep, svc.hibernate, svc.lock):
        res = fn(session_id="sess1")
        assert res.status == SystemControlStatus.FEATURE_DISABLED
        dry = fn(dry_run=True, session_id="sess1")
        assert dry.status == SystemControlStatus.DRY_RUN_COMPLETED
    assert bk.calls == []


def test_confirmation_expiry_single_use_mismatch_cross_session_and_cancel() -> None:
    now = [100.0]
    bk = _RecordingPowerBackend()
    mgr = PowerConfirmationManager(ttl_seconds=10.0, clock_fn=lambda: now[0])
    ctrl = PowerController(bk, confirmations=mgr, clock_fn=lambda: now[0])

    def _run(req: SystemControlRequest):
        return ctrl.execute(
            req,
            power_enabled=True,
            allow_shutdown=True,
            allow_restart=True,
            allow_system_shutdown_security=True,
            require_confirmation=True,
        )

    # 1. Request issues single-use confirmation
    p1 = _run(SystemControlRequest(operation=SystemControlOperation.POWER_SHUTDOWN, session_id="sA"))
    assert p1.status == SystemControlStatus.REQUIRES_CONFIRMATION
    cid = p1.confirmation_reference
    assert cid is not None

    # 2. Cross-session approval rejected
    r_cross = _run(
        SystemControlRequest(operation=SystemControlOperation.POWER_SHUTDOWN, session_id="sB", confirmation_reference=cid)
    )
    assert r_cross.status == SystemControlStatus.PERMISSION_DENIED
    assert r_cross.error_code == "CONFIRMATION_SESSION_MISMATCH"

    # 3. Wrong action approval rejected (shutdown token cannot execute restart)
    r_wrong = _run(
        SystemControlRequest(operation=SystemControlOperation.POWER_RESTART, session_id="sA", confirmation_reference=cid)
    )
    assert r_wrong.status == SystemControlStatus.PERMISSION_DENIED
    assert r_wrong.error_code == "CONFIRMATION_MISMATCH"

    # 4. Untrusted input source rejected
    r_src = _run(
        SystemControlRequest(
            operation=SystemControlOperation.POWER_SHUTDOWN,
            session_id="sA",
            confirmation_reference=cid,
            input_source="INTERNAL_WORKFLOW",
        )
    )
    assert r_src.status == SystemControlStatus.PERMISSION_DENIED

    # 5. Rejected / Expired tokens fail
    now[0] = 120.0
    r_exp = _run(
        SystemControlRequest(operation=SystemControlOperation.POWER_SHUTDOWN, session_id="sA", confirmation_reference=cid)
    )
    assert r_exp.status == SystemControlStatus.CONFIRMATION_EXPIRED
    assert bk.calls == []

    # 6. Fresh confirmation + cancellation before write prevents execution
    now[0] = 200.0
    p2 = _run(SystemControlRequest(operation=SystemControlOperation.POWER_SHUTDOWN, session_id="sA"))
    tok = threading.Event()
    tok.set()
    r_canc = _run(
        SystemControlRequest(
            operation=SystemControlOperation.POWER_SHUTDOWN,
            session_id="sA",
            confirmation_reference=p2.confirmation_reference,
            cancellation_token=tok,
        )
    )
    assert r_canc.status == SystemControlStatus.CANCELLED

    # 7. Forced shutdown always blocked even when allowed
    r_force = _run(
        SystemControlRequest(
            operation=SystemControlOperation.POWER_SHUTDOWN,
            arguments={"force": True},
            session_id="sA",
            confirmation_reference=p2.confirmation_reference,
        )
    )
    assert r_force.status == SystemControlStatus.PERMISSION_DENIED
    assert r_force.error_code == "FORCE_ACTION_FORBIDDEN"

    # 8. Single-use enforcement: valid use succeeds once, replay fails
    r_ok = _run(
        SystemControlRequest(
            operation=SystemControlOperation.POWER_SHUTDOWN,
            session_id="sA",
            confirmation_reference=p2.confirmation_reference,
        )
    )
    assert r_ok.status == SystemControlStatus.ACTION_REQUESTED_UNVERIFIED
    assert bk.calls == ["shutdown"]

    r_replay = _run(
        SystemControlRequest(
            operation=SystemControlOperation.POWER_SHUTDOWN,
            session_id="sA",
            confirmation_reference=p2.confirmation_reference,
        )
    )
    assert r_replay.status == SystemControlStatus.PERMISSION_DENIED
    assert r_replay.error_code == "CONFIRMATION_REUSED"
    assert bk.calls == ["shutdown"]
