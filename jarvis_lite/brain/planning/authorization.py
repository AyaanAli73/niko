"""Trusted execution policy, PermissionService checks, and session-bound PendingAIProposal management."""

from __future__ import annotations

import threading
import time

from jarvis_lite.brain.planning.action_schema import (
    AIProposal,
    AIProposalKind,
    AuthorizationDecision,
    AuthorizationStatus,
    CandidateCatalogSnapshot,
    EffectiveExecutionMode,
    PendingAIProposal,
    ProposalValidationReport,
    make_proposal_id,
    utc_now_iso,
)
from jarvis_lite.brain.planning.errors import (
    AI_CATALOG_STALE,
    AI_CONFIRMATION_EXPIRED,
    AI_CONFIRMATION_REQUIRED,
    AI_EXECUTION_DISABLED,
    AI_PERMISSION_DENIED,
    AI_PLANNER_DISABLED,
    AI_PROPOSAL_ALREADY_CONSUMED,
    AIPlannerError,
)
from jarvis_lite.brain.planning.tool_catalog import compute_policy_revision
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.confirmation import ToolConfirmationCoordinator
from jarvis_lite.tools.contracts import ToolDefinition, TrustedInputSource
from jarvis_lite.tools.permissions import ToolPermissionService


def resolve_effective_execution_mode(
    config: JarvisConfig | None,
    *,
    constrained_generation_verified: bool = True,
) -> EffectiveExecutionMode:
    """Apply strict precedence: safest configured safety barrier always wins."""
    if config is None:
        return EffectiveExecutionMode.PREVIEW_ONLY
    if not config.ai.enabled or not config.ai.planner.enabled:
        return EffectiveExecutionMode.PREVIEW_ONLY
    raw_mode = str(config.ai.planner.execution_mode).strip().lower()
    if raw_mode == "preview_only":
        return EffectiveExecutionMode.PREVIEW_ONLY
    if config.ai.planner.require_constrained_generation_for_execution and not constrained_generation_verified:
        return EffectiveExecutionMode.PREVIEW_ONLY
    # Note: APPROVED_LOW_RISK remains disabled until Part 5.5 evaluation + explicit opt-in
    return EffectiveExecutionMode.CONFIRM_EACH_ACTION


def format_confirmation_prompt(proposal: AIProposal) -> str:
    """Format a concise deterministic confirmation question for a validated AIProposal."""
    tid = proposal.tool_id or "action"
    args = proposal.arguments
    if tid == "apps.open":
        return f"Sir, aap {args.get('alias', 'application')} open karwana chahte hain. Confirm karein?"
    if tid == "audio.set_volume":
        return f"Sir, main system volume {args.get('percent')}% par set karunga. Confirm karein?"
    if tid == "browser.search_youtube":
        return f'Sir, main YouTube par "{args.get("query", "")}" search karunga. Confirm karein?'
    if tid == "browser.search_google":
        return f'Sir, main Google par "{args.get("query", "")}" search karunga. Confirm karein?'
    if tid == "workflows.run":
        return f"Sir, main '{args.get('workflow_id', 'workflow')}' workflow run karunga. Confirm karein?"
    return f"Sir, main '{tid}' ({args}) execute karunga. Confirm karein?"


class AIAuthorizationManager:
    """Session-local coordinator binding confirmations to exact catalog/target/session state."""

    def __init__(
        self,
        *,
        config: JarvisConfig | None = None,
        confirmation_coordinator: ToolConfirmationCoordinator | None = None,
        permission_service: ToolPermissionService | None = None,
    ) -> None:
        self._config = config
        ttl = float(config.ai.planner.proposal_ttl_seconds if config else 60)
        self._ttl = max(10.0, min(ttl, 300.0))
        self._confirm = confirmation_coordinator or ToolConfirmationCoordinator(ttl_seconds=self._ttl)
        self._perms = permission_service or ToolPermissionService()
        self._lock = threading.Lock()
        self._pending: dict[str, PendingAIProposal] = {}

    @property
    def confirmation_coordinator(self) -> ToolConfirmationCoordinator:
        return self._confirm

    def authorize_proposal(
        self,
        *,
        session_id: str,
        user_text: str,
        originating_request_id: str,
        validation_report: ProposalValidationReport,
        tool_definition: ToolDefinition,
        catalog_snapshot: CandidateCatalogSnapshot,
        constrained_generation_verified: bool = True,
        target_evidence: str = "",
    ) -> tuple[AuthorizationDecision, PendingAIProposal | None]:
        if not validation_report.valid or validation_report.proposal is None:
            return (
                AuthorizationDecision(
                    status=AuthorizationStatus.DENIED,
                    allowed_to_execute=False,
                    requires_confirmation=False,
                    effective_mode=EffectiveExecutionMode.PREVIEW_ONLY,
                    reason_code=validation_report.error_code or "AI_SCHEMA_INVALID",
                    message=validation_report.message or "Invalid proposal cannot be authorized.",
                ),
                None,
            )

        proposal = validation_report.proposal
        mode = resolve_effective_execution_mode(
            self._config,
            constrained_generation_verified=constrained_generation_verified,
        )

        if proposal.kind != AIProposalKind.ACTION:
            return (
                AuthorizationDecision(
                    status=AuthorizationStatus.PREVIEW_ONLY,
                    allowed_to_execute=False,
                    requires_confirmation=False,
                    effective_mode=mode,
                    message="Non-action proposal requires no execution.",
                ),
                None,
            )

        if self._config is not None and not self._config.ai.planner.enabled:
            return (
                AuthorizationDecision(
                    status=AuthorizationStatus.PREVIEW_ONLY,
                    allowed_to_execute=False,
                    requires_confirmation=False,
                    effective_mode=EffectiveExecutionMode.PREVIEW_ONLY,
                    reason_code=AI_PLANNER_DISABLED,
                    message="AI planner execution is disabled ([ai.planner].enabled = false); preview only.",
                ),
                None,
            )

        if mode == EffectiveExecutionMode.PREVIEW_ONLY:
            return (
                AuthorizationDecision(
                    status=AuthorizationStatus.PREVIEW_ONLY,
                    allowed_to_execute=False,
                    requires_confirmation=False,
                    effective_mode=EffectiveExecutionMode.PREVIEW_ONLY,
                    reason_code=AI_EXECUTION_DISABLED,
                    message="Execution mode is preview_only; validated action proposal was not executed.",
                ),
                None,
            )

        perm = self._perms.evaluate(
            tool_definition,
            config=self._config,
            input_source=TrustedInputSource.LOCAL_AI,
            dry_run=False,
            deny_unknown_permissions=(self._config.permissions.deny_unknown_permissions if self._config else True),
        )
        if not perm.allowed and perm.decision == "DENY":
            return (
                AuthorizationDecision(
                    status=AuthorizationStatus.DENIED,
                    allowed_to_execute=False,
                    requires_confirmation=False,
                    effective_mode=mode,
                    reason_code=AI_PERMISSION_DENIED,
                    message=perm.safe_message,
                ),
                None,
            )

        # CONFIRM_EACH_ACTION: issue bound single-use PendingAIProposal + ToolConfirmationChallenge
        pid = make_proposal_id()
        target_id = target_evidence or f"{proposal.tool_id}:{proposal.content_hash()[:12]}"
        chal = self._confirm.issue(
            session_id=session_id,
            tool_id=tool_definition.tool_id,
            arguments=dict(validation_report.validated_arguments),
            target_identity=target_id,
            scope="ai_planner_action",
        )
        now_m = time.monotonic()
        pending = PendingAIProposal(
            proposal_id=pid,
            originating_request_id=originating_request_id,
            original_user_text=user_text,
            session_id=session_id,
            canonical_proposal=proposal,
            validated_arguments=dict(validation_report.validated_arguments),
            catalog_hash=catalog_snapshot.catalog_hash,
            policy_revision=catalog_snapshot.policy_revision,
            confirmation_id=chal.confirmation_id,
            target_evidence=target_id,
            authorization_state=AuthorizationStatus.CONFIRMATION_REQUIRED.value,
            created_at=utc_now_iso(),
            expires_at=utc_now_iso(offset_seconds=self._ttl),
            created_monotonic=now_m,
            expires_monotonic=now_m + self._ttl,
        )
        with self._lock:
            self._pending[pid] = pending

        prompt = format_confirmation_prompt(proposal)
        return (
            AuthorizationDecision(
                status=AuthorizationStatus.CONFIRMATION_REQUIRED,
                allowed_to_execute=False,
                requires_confirmation=True,
                effective_mode=mode,
                reason_code=AI_CONFIRMATION_REQUIRED,
                message=prompt,
                pending_proposal_id=pid,
                confirmation_id=chal.confirmation_id,
                confirmation_prompt=prompt,
            ),
            pending,
        )

    def list_pending(self, *, session_id: str) -> list[PendingAIProposal]:
        now_m = time.monotonic()
        with self._lock:
            return [
                p
                for p in self._pending.values()
                if p.session_id == session_id and not p.consumed and not p.cancelled and not p.is_expired(now_monotonic=now_m)
            ]

    def get_pending(self, proposal_id: str | None = None, *, session_id: str) -> PendingAIProposal | None:
        with self._lock:
            if proposal_id:
                p = self._pending.get(proposal_id)
                return p if (p is not None and p.session_id == session_id) else None
            active = [
                p
                for p in self._pending.values()
                if p.session_id == session_id and not p.consumed and not p.cancelled and not p.is_expired()
            ]
            return active[-1] if active else None

    def cancel_pending(self, proposal_id: str | None = None, *, session_id: str) -> int:
        with self._lock:
            count = 0
            for p in self._pending.values():
                if p.session_id != session_id:
                    continue
                if proposal_id is None or p.proposal_id == proposal_id:
                    if not p.consumed and not p.cancelled:
                        p.cancelled = True
                        self._confirm.reject(p.confirmation_id, session_id=session_id)
                        count += 1
            return count

    def clear_session(self, session_id: str) -> None:
        with self._lock:
            for k in [pid for pid, p in self._pending.items() if p.session_id == session_id]:
                self._pending.pop(k, None)

    def consume_for_execution(
        self,
        *,
        proposal_id: str,
        session_id: str,
        current_config: JarvisConfig | None,
        current_target_evidence: str | None = None,
    ) -> PendingAIProposal:
        """Verify pending proposal binding cleanly and consume it single-use."""
        with self._lock:
            p = self._pending.get(proposal_id)
            if p is None or p.session_id != session_id:
                raise AIPlannerError("Pending AI proposal not found for active session.", AI_CONFIRMATION_REQUIRED)
            if p.consumed:
                raise AIPlannerError("Pending AI proposal was already consumed.", AI_PROPOSAL_ALREADY_CONSUMED)
            if p.cancelled:
                raise AIPlannerError("Pending AI proposal was cancelled.", "AI_EXECUTION_CANCELLED")
            if p.is_expired():
                raise AIPlannerError("Pending AI proposal confirmation has expired.", AI_CONFIRMATION_EXPIRED)
            if current_config is not None and p.policy_revision != compute_policy_revision(current_config):
                raise AIPlannerError(
                    "Security policy changed after confirmation was issued; please re-plan.",
                    AI_CATALOG_STALE,
                )
            if current_target_evidence is not None and p.target_evidence != current_target_evidence:
                raise AIPlannerError(
                    "Target evidence changed after proposal creation; confirmation invalidated.",
                    AI_CONFIRMATION_REQUIRED,
                )

            try:
                self._confirm.verify_and_consume(
                    confirmation_id=p.confirmation_id,
                    session_id=session_id,
                    tool_id=p.canonical_proposal.tool_id or "",
                    arguments=dict(p.validated_arguments),
                    target_identity=p.target_evidence,
                )
            except Exception as exc:
                code = getattr(exc, "error_code", AI_CONFIRMATION_REQUIRED)
                mapped = AI_CONFIRMATION_EXPIRED if code == "CONFIRMATION_EXPIRED" else AI_CONFIRMATION_REQUIRED
                raise AIPlannerError(str(exc), mapped) from exc

            p.consumed = True
            p.authorization_state = "CONSUMED"
            return p
