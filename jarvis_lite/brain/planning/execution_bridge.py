"""Deterministic execution bridge translating verified AIProposals into canonical ToolRequests."""

from __future__ import annotations

import logging
import threading
from typing import Any

from jarvis_lite.brain.planning.action_schema import PendingAIProposal
from jarvis_lite.brain.planning.authorization import AIAuthorizationManager
from jarvis_lite.brain.planning.errors import AI_TOOL_NOT_ELIGIBLE, AIPlannerError
from jarvis_lite.brain.planning.tool_catalog import is_tool_eligible_for_ai
from jarvis_lite.config.schema import EffectiveConfigSnapshot
from jarvis_lite.tools.availability import evaluate_tool_availability
from jarvis_lite.tools.context import create_trusted_context
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    ToolRequest,
    TrustedInputSource,
)
from jarvis_lite.tools.executor import ToolExecutor
from jarvis_lite.tools.permissions import ToolPermissionService
from jarvis_lite.tools.schemas import validate_tool_request


class AIExecutionBridge:
    """Executes ONLY validated, authorized, single-use AIProposals via ToolExecutor."""

    def __init__(
        self,
        *,
        tool_executor: ToolExecutor,
        authorization_manager: AIAuthorizationManager,
        permission_service: ToolPermissionService | None = None,
    ) -> None:
        self._executor = tool_executor
        self._auth = authorization_manager
        self._perms = permission_service or ToolPermissionService()

    def execute_confirmed_proposal(
        self,
        *,
        proposal_id: str,
        session_id: str,
        config_snapshot: EffectiveConfigSnapshot | None,
        cancellation_token: threading.Event | None = None,
        logger: logging.Logger | None = None,
        services: dict[str, Any] | None = None,
        current_target_evidence: str | None = None,
    ) -> tuple[PendingAIProposal | None, ActionResult]:
        cfg = config_snapshot.config if config_snapshot else None
        tid_fallback = "unknown"

        if cancellation_token is not None and cancellation_token.is_set():
            return None, ActionResult(
                tool_id=tid_fallback,
                status=ActionResultStatus.CANCELLED,
                outcome=ActionOutcome.CANCELLED,
                safe_message="Cancelled prior to AI proposal execution.",
                verification={"method": "NOT_EXECUTED", "verified": False},
                error_code="AI_EXECUTION_CANCELLED",
            )

        try:
            consumed = self._auth.consume_for_execution(
                proposal_id=proposal_id,
                session_id=session_id,
                current_config=cfg,
                current_target_evidence=current_target_evidence,
            )
        except AIPlannerError as exc:
            return None, ActionResult(
                tool_id=tid_fallback,
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.FAILED,
                safe_message=exc.message,
                verification={"method": "NOT_EXECUTED", "verified": False},
                error_code=exc.error_code,
            )

        tid = consumed.canonical_proposal.tool_id or tid_fallback
        defn = self._executor.registry.get(tid)
        if defn is None:
            return consumed, ActionResult(
                request_id=consumed.originating_request_id,
                tool_id=tid,
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.FAILED,
                safe_message=f"Tool '{tid}' is no longer registered.",
                verification={"method": "NOT_EXECUTED", "verified": False},
                error_code="AI_TOOL_UNKNOWN",
            )

        elig_ok, elig_msg = is_tool_eligible_for_ai(defn)
        if not elig_ok:
            return consumed, ActionResult(
                request_id=consumed.originating_request_id,
                tool_id=tid,
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.PERMISSION_DENIED,
                safe_message=elig_msg or "Tool is not eligible for AI execution.",
                verification={"method": "NOT_EXECUTED", "verified": False},
                error_code=AI_TOOL_NOT_ELIGIBLE,
            )

        avail = evaluate_tool_availability(defn, cfg)
        if not avail.operational:
            return consumed, ActionResult(
                request_id=consumed.originating_request_id,
                tool_id=tid,
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.FEATURE_DISABLED,
                safe_message=avail.reason,
                verification={"method": "NOT_EXECUTED", "verified": False},
                error_code=avail.error_code or "CAPABILITY_UNAVAILABLE",
            )

        req = ToolRequest(
            request_id=consumed.originating_request_id,
            tool_id=defn.tool_id,
            arguments=dict(consumed.validated_arguments),
            dry_run=False,
            confirmation_reference=consumed.confirmation_id,
        )
        try:
            validated_args = validate_tool_request(req, defn.input_schema, strict=True)
        except Exception as exc:  # noqa: BLE001
            return consumed, ActionResult(
                request_id=consumed.originating_request_id,
                tool_id=tid,
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.INVALID_ARGUMENT,
                safe_message=str(exc),
                verification={"method": "NOT_EXECUTED", "verified": False},
                error_code="AI_ARGUMENT_INVALID",
            )

        # Build server-side trusted ExecutionContext marking AI provenance safely;
        # after explicit single-use confirmation above, check base permission policy (never TRUSTED bypass!).
        perm = self._perms.evaluate(
            defn,
            config=cfg,
            input_source=TrustedInputSource.LOCAL_AI,
            dry_run=False,
            deny_unknown_permissions=(cfg.permissions.deny_unknown_permissions if cfg else True),
        )
        if not perm.allowed and perm.decision == "DENY":
            return consumed, ActionResult(
                request_id=consumed.originating_request_id,
                tool_id=tid,
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.PERMISSION_DENIED,
                safe_message=perm.safe_message,
                verification={"method": "NOT_EXECUTED", "verified": False},
                error_code="AI_PERMISSION_DENIED",
            )

        # Note: if risk == DISRUPTIVE, ToolPermissionService blocks LOCAL_AI UNLESS confirmed via interactive user confirmation.
        # Because user explicitly confirmed PendingAIProposal above, we construct trusted CLI-authorized confirmation context
        # while attaching planner provenance in internal service metadata (never writable by model JSON).
        exec_src = (
            TrustedInputSource.CLI_INTERACTIVE
            if (defn.risk_level.value == "DISRUPTIVE" and consumed.confirmation_id)
            else TrustedInputSource.LOCAL_AI
        )
        ctx_services = dict(services) if services else {}
        ctx_services["_ai_planner_provenance"] = {
            "proposal_id": consumed.proposal_id,
            "catalog_hash": consumed.catalog_hash,
            "confirmation_id": consumed.confirmation_id,
            "input_source": TrustedInputSource.LOCAL_AI.value,
        }
        ctx = create_trusted_context(
            session_id=session_id,
            input_source=exec_src,
            config_snapshot=config_snapshot,
            permission_service=self._perms,
            confirmation_service=self._auth.confirmation_coordinator,
            cancellation_token=cancellation_token,
            logger=logger,
            services=ctx_services,
        )
        sanitized = ToolRequest(
            request_id=consumed.originating_request_id,
            tool_id=defn.tool_id,
            arguments=validated_args,
            dry_run=False,
            confirmation_reference=consumed.confirmation_id,
        )
        result = self._executor.execute(sanitized, ctx)
        return consumed, result
