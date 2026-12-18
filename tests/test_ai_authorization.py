"""Tests for AIAuthorizationManager (preview-only precedence, confirmation binding, TTL, & single-use)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from jarvis_lite.brain.planning.action_schema import AuthorizationStatus, EffectiveExecutionMode
from jarvis_lite.brain.planning.authorization import (
    AIAuthorizationManager,
    resolve_effective_execution_mode,
)
from jarvis_lite.brain.planning.catalog_selector import CandidateSelector
from jarvis_lite.brain.planning.errors import (
    AI_CATALOG_STALE,
    AI_CONFIRMATION_EXPIRED,
    AI_CONFIRMATION_REQUIRED,
    AI_EXECUTION_DISABLED,
    AI_PLANNER_DISABLED,
    AI_PROPOSAL_ALREADY_CONSUMED,
    AIPlannerError,
)
from jarvis_lite.brain.planning.proposal_validator import ProposalValidator
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.confirmation import ToolConfirmationCoordinator
from jarvis_lite.tools.registry import ToolRegistry


def _setup(execution_mode: str = "confirm_each_action", planner_enabled: bool = True, ttl: int = 60):
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={
            "ai": {
                "enabled": True,
                "planner": {
                    "enabled": planner_enabled,
                    "execution_mode": execution_mode,
                    "proposal_ttl_seconds": ttl,
                },
            }
        }
    ).config
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    selector = CandidateSelector(tool_registry=treg, config=cfg)
    cands, snap = selector.select_candidates(user_text="Open Notepad", request_id="auth-req")
    val = ProposalValidator(tool_registry=treg, config=cfg)
    vrep = val.validate_raw_proposal(
        raw_text='{"schema_version":1,"kind":"action","tool_id":"apps.open","arguments":{"alias":"notepad"}}',
        user_text="Open Notepad",
        catalog_snapshot=snap,
        request_id="auth-req",
    )
    assert vrep.valid is True
    return cfg, treg, treg.get("apps.open"), snap, vrep


def test_execution_mode_precedence_and_preview_isolation() -> None:
    cfg_dis, treg, defn, snap, vrep = _setup(execution_mode="confirm_each_action", planner_enabled=False)
    assert resolve_effective_execution_mode(cfg_dis) == EffectiveExecutionMode.PREVIEW_ONLY
    mgr = AIAuthorizationManager(config=cfg_dis)
    dec, pending = mgr.authorize_proposal(
        session_id="s1",
        user_text="Open Notepad",
        originating_request_id="auth-req",
        validation_report=vrep,
        tool_definition=defn,
        catalog_snapshot=snap,
    )
    assert dec.allowed_to_execute is False and pending is None
    assert dec.reason_code == AI_PLANNER_DISABLED

    cfg_prev, treg, defn, snap, vrep = _setup(execution_mode="preview_only", planner_enabled=True)
    mgr2 = AIAuthorizationManager(config=cfg_prev)
    dec2, pending2 = mgr2.authorize_proposal(
        session_id="s1",
        user_text="Open Notepad",
        originating_request_id="auth-req",
        validation_report=vrep,
        tool_definition=defn,
        catalog_snapshot=snap,
    )
    assert dec2.status == AuthorizationStatus.PREVIEW_ONLY and dec2.reason_code == AI_EXECUTION_DISABLED
    assert pending2 is None


def test_confirmation_binding_single_use_cancel_expiry_and_policy_change() -> None:
    now = [100.0]
    cfg, treg, defn, snap, vrep = _setup(execution_mode="confirm_each_action", planner_enabled=True, ttl=30)
    confirm = ToolConfirmationCoordinator(ttl_seconds=30.0, clock_fn=lambda: now[0])
    mgr = AIAuthorizationManager(config=cfg, confirmation_coordinator=confirm)

    dec, pending = mgr.authorize_proposal(
        session_id="sess-A",
        user_text="Open Notepad",
        originating_request_id="auth-req",
        validation_report=vrep,
        tool_definition=defn,
        catalog_snapshot=snap,
        target_evidence="apps.open:notepad",
    )
    assert dec.status == AuthorizationStatus.CONFIRMATION_REQUIRED and pending is not None

    # Cross-session forbidden
    with pytest.raises(AIPlannerError) as exc_sess:
        mgr.consume_for_execution(proposal_id=pending.proposal_id, session_id="sess-B", current_config=cfg)
    assert exc_sess.value.error_code == AI_CONFIRMATION_REQUIRED

    # Target identity mismatch forbidden
    with pytest.raises(AIPlannerError) as exc_tgt:
        mgr.consume_for_execution(
            proposal_id=pending.proposal_id,
            session_id="sess-A",
            current_config=cfg,
            current_target_evidence="apps.open:calculator",
        )
    assert exc_tgt.value.error_code == AI_CONFIRMATION_REQUIRED

    # Policy change invalidates
    changed_cfg = replace(cfg, automation=replace(cfg.automation, application_launch_enabled=False))
    with pytest.raises(AIPlannerError) as exc_pol:
        mgr.consume_for_execution(proposal_id=pending.proposal_id, session_id="sess-A", current_config=changed_cfg)
    assert exc_pol.value.error_code == AI_CATALOG_STALE

    # Consume once succeeds, second consume rejected
    consumed = mgr.consume_for_execution(proposal_id=pending.proposal_id, session_id="sess-A", current_config=cfg)
    assert consumed.consumed is True
    with pytest.raises(AIPlannerError) as exc_dup:
        mgr.consume_for_execution(proposal_id=pending.proposal_id, session_id="sess-A", current_config=cfg)
    assert exc_dup.value.error_code == AI_PROPOSAL_ALREADY_CONSUMED

    # Expiry check
    dec2, pending2 = mgr.authorize_proposal(
        session_id="sess-A",
        user_text="Open Notepad",
        originating_request_id="auth-req-2",
        validation_report=vrep,
        tool_definition=defn,
        catalog_snapshot=snap,
    )
    assert pending2 is not None
    now[0] += 40.0
    with pytest.raises(AIPlannerError) as exc_exp:
        mgr.consume_for_execution(proposal_id=pending2.proposal_id, session_id="sess-A", current_config=cfg)
    assert exc_exp.value.error_code == AI_CONFIRMATION_EXPIRED
