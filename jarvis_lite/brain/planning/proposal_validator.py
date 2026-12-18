"""Independent 18-step validator for untrusted structured AI proposals."""

from __future__ import annotations

import time
from typing import Any

from jarvis_lite.brain.aliases import AliasResolver
from jarvis_lite.brain.planning.action_schema import (
    AIProposal,
    AIProposalKind,
    CandidateCatalogSnapshot,
    ProposalValidationReport,
)
from jarvis_lite.brain.planning.argument_grounding import evaluate_argument_grounding
from jarvis_lite.brain.planning.errors import (
    AI_ARGUMENT_INVALID,
    AI_CATALOG_INVALID,
    AI_CATALOG_STALE,
    AI_PERMISSION_DENIED,
    AI_TOOL_NOT_ELIGIBLE,
    AI_TOOL_NOT_IN_CATALOG,
    AI_TOOL_UNKNOWN,
    AIPlannerError,
)
from jarvis_lite.brain.planning.intent_guard import evaluate_intent_grounding
from jarvis_lite.brain.planning.proposal_parser import parse_ai_proposal
from jarvis_lite.brain.planning.strict_json import parse_strict_json
from jarvis_lite.brain.planning.tool_catalog import compute_policy_revision, is_tool_eligible_for_ai
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.availability import evaluate_tool_availability
from jarvis_lite.tools.contracts import ToolRequest, TrustedInputSource
from jarvis_lite.tools.errors import ToolError, ToolValidationError
from jarvis_lite.tools.permissions import ToolPermissionService
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.schemas import validate_tool_request


class ProposalValidator:
    """Validates syntax, schema, catalog snapshot, exact tool ID, arguments, grounding, and permissions."""

    def __init__(
        self,
        *,
        tool_registry: ToolRegistry,
        config: JarvisConfig | None = None,
        alias_resolver: AliasResolver | None = None,
        permission_service: ToolPermissionService | None = None,
    ) -> None:
        self._registry = tool_registry
        self._config = config
        pref_browser = config.applications.preferred_browser if config else "google_chrome"
        self._aliases = alias_resolver or AliasResolver(preferred_browser=pref_browser)
        self._permissions = permission_service or ToolPermissionService()

    def validate_raw_proposal(
        self,
        *,
        raw_text: str | bytes | dict[str, Any],
        user_text: str,
        catalog_snapshot: CandidateCatalogSnapshot,
        request_id: str | None = None,
    ) -> ProposalValidationReport:
        t0 = time.perf_counter()

        def _done(report: ProposalValidationReport) -> ProposalValidationReport:
            ms = round((time.perf_counter() - t0) * 1000.0, 3)
            return ProposalValidationReport(
                valid=report.valid,
                proposal=report.proposal,
                tool_id=report.tool_id,
                validated_arguments=report.validated_arguments,
                risk_level=report.risk_level,
                requires_confirmation=report.requires_confirmation,
                grounding_notes=report.grounding_notes,
                error_code=report.error_code,
                message=report.message,
                validation_duration_ms=ms,
            )

        max_bytes = self._config.ai.planner.max_response_bytes if self._config else 8192
        max_depth = self._config.ai.planner.max_json_depth if self._config else 12

        # Steps 1..4: Response integrity, strict JSON syntax, AIProposal schema & kind
        try:
            if isinstance(raw_text, dict):
                import json

                # Re-encode through strict JSON parser so NaN/Inf/bytes/depth are still validated uniformly
                raw_payload = json.dumps(raw_text, allow_nan=False)
                obj = parse_strict_json(raw_payload, max_bytes=max_bytes, max_depth=max_depth)
            else:
                obj = parse_strict_json(raw_text, max_bytes=max_bytes, max_depth=max_depth)
            proposal = parse_ai_proposal(obj)
        except AIPlannerError as exc:
            return _done(ProposalValidationReport(valid=False, error_code=exc.error_code, message=exc.message))
        except ValueError as exc:
            return _done(ProposalValidationReport(valid=False, error_code="AI_JSON_INVALID", message=str(exc)))

        # Non-action proposals never enter tool-execution validation
        if proposal.kind != AIProposalKind.ACTION:
            return _done(
                ProposalValidationReport(
                    valid=True,
                    proposal=proposal,
                    requires_confirmation=False,
                    message=f"Validated non-executing '{proposal.kind.value}' proposal.",
                )
            )

        # Steps 5..7: Snapshot validity, request binding, policy freshness, & catalog membership
        if catalog_snapshot.is_expired():
            return _done(
                ProposalValidationReport(
                    valid=False,
                    proposal=proposal,
                    error_code=AI_CATALOG_STALE,
                    message="Candidate catalog snapshot expired before validation.",
                )
            )
        if request_id is not None and catalog_snapshot.request_id != request_id:
            return _done(
                ProposalValidationReport(
                    valid=False,
                    proposal=proposal,
                    error_code=AI_CATALOG_INVALID,
                    message="Proposal snapshot request_id mismatch.",
                )
            )
        if catalog_snapshot.policy_revision != compute_policy_revision(self._config):
            return _done(
                ProposalValidationReport(
                    valid=False,
                    proposal=proposal,
                    error_code=AI_CATALOG_STALE,
                    message="Security or tool policy changed since candidate catalog generation.",
                )
            )

        tid = proposal.tool_id or ""

        # Step 6..8: Global exact ToolRegistry check FIRST (no fuzzy repair, unknown tools clearly flagged),
        # then eligibility & candidate snapshot membership
        canonical_resolved = self._registry.resolve_alias(tid)
        defn = self._registry.get(tid)
        if defn is None or canonical_resolved != tid:
            return _done(
                ProposalValidationReport(
                    valid=False,
                    proposal=proposal,
                    tool_id=tid,
                    error_code=AI_TOOL_UNKNOWN,
                    message=f"Rejected unknown or non-canonical tool identifier '{tid}'.",
                )
            )

        eligible, elig_reason = is_tool_eligible_for_ai(defn)
        if not eligible:
            return _done(
                ProposalValidationReport(
                    valid=False,
                    proposal=proposal,
                    tool_id=tid,
                    error_code=AI_TOOL_NOT_ELIGIBLE,
                    message=elig_reason or f"Tool '{tid}' is excluded from AI planner execution.",
                )
            )

        if not catalog_snapshot.contains_tool(tid):
            return _done(
                ProposalValidationReport(
                    valid=False,
                    proposal=proposal,
                    tool_id=tid,
                    error_code=AI_TOOL_NOT_IN_CATALOG,
                    message=f"Tool '{tid}' was not included in this request's candidate catalog snapshot.",
                )
            )

        # Step 7b: Operational availability check
        avail = evaluate_tool_availability(defn, self._config)
        if not avail.operational:
            return _done(
                ProposalValidationReport(
                    valid=False,
                    proposal=proposal,
                    tool_id=tid,
                    error_code=avail.error_code or "CAPABILITY_UNAVAILABLE",
                    message=avail.reason,
                )
            )

        # Steps 8..11: Authoritative typed ToolRequest & ObjectSchema validation
        req = ToolRequest(tool_id=defn.tool_id, arguments=dict(proposal.arguments))
        try:
            validated_args = validate_tool_request(req, defn.input_schema, strict=True)
        except (ToolValidationError, ToolError) as exc:
            return _done(
                ProposalValidationReport(
                    valid=False,
                    proposal=proposal,
                    tool_id=tid,
                    error_code=AI_ARGUMENT_INVALID,
                    message=str(exc),
                )
            )

        # Step 12..13: Intent grounding & literal/argument grounding
        require_intent = self._config.ai.planner.require_intent_grounding if self._config else True
        if require_intent:
            intent_ok, intent_code, intent_msg = evaluate_intent_grounding(
                user_text,
                proposal,
                tool_definition=defn,
                alias_resolver=self._aliases,
            )
            if not intent_ok:
                return _done(
                    ProposalValidationReport(
                        valid=False,
                        proposal=proposal,
                        tool_id=tid,
                        error_code=intent_code,
                        message=intent_msg,
                    )
                )

        require_arg_ground = self._config.ai.planner.require_argument_grounding if self._config else True
        grounded_args = validated_args
        if require_arg_ground:
            ground_ok, grounded_args, ground_code, ground_msg = evaluate_argument_grounding(
                user_text,
                AIProposal(
                    schema_version=proposal.schema_version,
                    kind=proposal.kind,
                    tool_id=tid,
                    arguments=validated_args,
                ),
                tool_definition=defn,
                config=self._config,
                alias_resolver=self._aliases,
            )
            if not ground_ok:
                return _done(
                    ProposalValidationReport(
                        valid=False,
                        proposal=proposal,
                        tool_id=tid,
                        error_code=ground_code,
                        message=ground_msg,
                    )
                )

        # Re-validate after alias/literal normalization
        try:
            final_args = validate_tool_request(
                ToolRequest(tool_id=defn.tool_id, arguments=grounded_args),
                defn.input_schema,
                strict=True,
            )
        except (ToolValidationError, ToolError) as exc:
            return _done(
                ProposalValidationReport(
                    valid=False,
                    proposal=proposal,
                    tool_id=tid,
                    error_code=AI_ARGUMENT_INVALID,
                    message=str(exc),
                )
            )

        # Steps 14..16: Permission evaluation via centralized ToolPermissionService
        deny_unk = self._config.permissions.deny_unknown_permissions if self._config else True
        perm = self._permissions.evaluate(
            defn,
            config=self._config,
            input_source=TrustedInputSource.LOCAL_AI,
            dry_run=False,
            deny_unknown_permissions=deny_unk,
        )
        if not perm.allowed and perm.decision == "DENY":
            return _done(
                ProposalValidationReport(
                    valid=False,
                    proposal=proposal,
                    tool_id=tid,
                    error_code=AI_PERMISSION_DENIED,
                    message=perm.safe_message,
                )
            )

        canonical_prop = AIProposal(
            schema_version=proposal.schema_version,
            kind=AIProposalKind.ACTION,
            tool_id=defn.tool_id,
            arguments=final_args,
        )
        return _done(
            ProposalValidationReport(
                valid=True,
                proposal=canonical_prop,
                tool_id=defn.tool_id,
                validated_arguments=final_args,
                risk_level=defn.risk_level.value,
                requires_confirmation=True,
                grounding_notes=("intent_grounded", "arguments_grounded", f"risk={defn.risk_level.value}"),
                message=f"Proposal '{defn.tool_id}' validated and awaiting authorization.",
            )
        )
