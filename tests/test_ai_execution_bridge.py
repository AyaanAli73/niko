"""Tests for AIExecutionBridge routing confirmed proposals cleanly through mocked ToolExecutor."""

from __future__ import annotations

import threading
from dataclasses import replace

from jarvis_lite.brain.planning.authorization import AIAuthorizationManager
from jarvis_lite.brain.planning.catalog_selector import CandidateSelector
from jarvis_lite.brain.planning.execution_bridge import AIExecutionBridge
from jarvis_lite.brain.planning.proposal_validator import ProposalValidator
from jarvis_lite.brain.planning.response_formatter import format_proposal_outcome_message
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    ToolRequest,
)
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.registry import ToolRegistry


class _FakeToolExecutor(ToolExecutor):
    def __init__(self, reg: ToolRegistry, next_result: ActionResult) -> None:
        super().__init__(reg)
        self.calls: list[tuple[ToolRequest, object]] = []
        self._next = next_result

    def execute(self, request: ToolRequest, context) -> ActionResult:
        self.calls.append((request, context))
        return self._next


def _prepare(outcome: ActionOutcome = ActionOutcome.VERIFIED, status: ActionResultStatus = ActionResultStatus.OK):
    root = resolve_project_root()
    snap_cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={"ai": {"enabled": True, "planner": {"enabled": True, "execution_mode": "confirm_each_action"}}}
    )
    cfg = snap_cfg.config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    selector = CandidateSelector(tool_registry=treg, config=cfg)
    _, cat_snap = selector.select_candidates(user_text="Open Notepad", request_id="br-1")
    validator = ProposalValidator(tool_registry=treg, config=cfg)
    vrep = validator.validate_raw_proposal(
        raw_text='{"schema_version":1,"kind":"action","tool_id":"apps.open","arguments":{"alias":"notepad"}}',
        user_text="Open Notepad",
        catalog_snapshot=cat_snap,
        request_id="br-1",
    )
    auth = AIAuthorizationManager(config=cfg)
    _dec, pending = auth.authorize_proposal(
        session_id="sess-bridge",
        user_text="Open Notepad",
        originating_request_id="br-1",
        validation_report=vrep,
        tool_definition=treg.get("apps.open"),
        catalog_snapshot=cat_snap,
    )
    assert pending is not None
    fake_res = ActionResult(
        request_id="br-1",
        tool_id="apps.open",
        status=status,
        outcome=outcome,
        safe_message="Mocked launch outcome.",
        observed_state={"alias": "notepad", "display_name": "Notepad"},
    )
    exec_fake = _FakeToolExecutor(treg, fake_res)
    bridge = AIExecutionBridge(tool_executor=exec_fake, authorization_manager=auth)
    return snap_cfg, auth, pending, exec_fake, bridge


def test_execution_bridge_runs_confirmed_proposal_and_reports_outcome() -> None:
    snap_cfg, _auth, pending, exec_fake, bridge = _prepare(ActionOutcome.VERIFIED, ActionResultStatus.OK)
    consumed, res = bridge.execute_confirmed_proposal(
        proposal_id=pending.proposal_id,
        session_id="sess-bridge",
        config_snapshot=snap_cfg,
    )
    assert consumed is not None and len(exec_fake.calls) == 1
    assert res.outcome == ActionOutcome.VERIFIED
    req, ctx = exec_fake.calls[0]
    assert req.tool_id == "apps.open" and req.arguments == {"alias": "notepad"}
    assert ctx.services["_ai_planner_provenance"]["proposal_id"] == pending.proposal_id
    assert "open kar diya hai" in format_proposal_outcome_message(proposal=consumed.canonical_proposal, action_result=res)


def test_execution_bridge_honestly_reports_unverified_and_failed_outcomes() -> None:
    snap_cfg, _auth, pending_u, _exec_u, bridge_u = _prepare(ActionOutcome.UNVERIFIED, ActionResultStatus.OK)
    c_u, res_u = bridge_u.execute_confirmed_proposal(
        proposal_id=pending_u.proposal_id,
        session_id="sess-bridge",
        config_snapshot=snap_cfg,
    )
    assert "verify nahi ho payi" in format_proposal_outcome_message(proposal=c_u.canonical_proposal, action_result=res_u)

    snap_cfg2, _auth2, pending_f, _exec_f, bridge_f = _prepare(ActionOutcome.FAILED, ActionResultStatus.FAILED)
    c_f, res_f = bridge_f.execute_confirmed_proposal(
        proposal_id=pending_f.proposal_id,
        session_id="sess-bridge",
        config_snapshot=snap_cfg2,
    )
    assert "complete nahi ho paya" in format_proposal_outcome_message(proposal=c_f.canonical_proposal, action_result=res_f)


def test_execution_bridge_blocks_pre_cancelled_and_disabled_tool() -> None:
    snap_cfg, _auth, pending, exec_fake, bridge = _prepare()
    ev = threading.Event()
    ev.set()
    _c, res = bridge.execute_confirmed_proposal(
        proposal_id=pending.proposal_id,
        session_id="sess-bridge",
        config_snapshot=snap_cfg,
        cancellation_token=ev,
    )
    assert res.status == ActionResultStatus.CANCELLED
    assert len(exec_fake.calls) == 0

    # Tool disabled after proposal generation -> policy revision catches or availability blocks cleanly
    dis_snap = replace(
        snap_cfg,
        config=replace(snap_cfg.config, automation=replace(snap_cfg.config.automation, application_launch_enabled=False)),
    )
    _c2, res2 = bridge.execute_confirmed_proposal(
        proposal_id=pending.proposal_id,
        session_id="sess-bridge",
        config_snapshot=dis_snap,
    )
    assert res2.status == ActionResultStatus.FAILED
    assert len(exec_fake.calls) == 0
