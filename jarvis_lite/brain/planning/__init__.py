"""Phase 05 Part 5.3 Structured AI Action Schema & Safe Hybrid Planning Package."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from jarvis_lite.brain.aliases import AliasResolver
from jarvis_lite.brain.planning.action_schema import (
    AIProposal,
    AIProposalKind,
    AuthorizationDecision,
    AuthorizationStatus,
    CandidateCatalogSnapshot,
    EffectiveExecutionMode,
    PendingAIProposal,
    ProposalValidationReport,
)
from jarvis_lite.brain.planning.authorization import (
    AIAuthorizationManager,
    resolve_effective_execution_mode,
)
from jarvis_lite.brain.planning.catalog_selector import CandidateSelector
from jarvis_lite.brain.planning.diagnostics import inspect_planner_readiness, log_planner_event
from jarvis_lite.brain.planning.errors import (
    AI_CATALOG_EMPTY,
    AI_EXECUTION_CANCELLED,
    AI_PLANNER_DISABLED,
)
from jarvis_lite.brain.planning.execution_bridge import AIExecutionBridge
from jarvis_lite.brain.planning.prompt_builder import PlannerPromptBuilder
from jarvis_lite.brain.planning.proposal_parser import parse_ai_proposal
from jarvis_lite.brain.planning.proposal_validator import ProposalValidator
from jarvis_lite.brain.planning.response_formatter import format_proposal_outcome_message
from jarvis_lite.brain.planning.strict_json import parse_strict_json
from jarvis_lite.brain.planning.structured_generation import StructuredGenerator
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.registry import ToolRegistry


class StructuredPlannerOrchestrator:
    """Coordinates compact candidate selection, constrained generation, independent validation, and pending authorization."""

    def __init__(
        self,
        *,
        tool_registry: ToolRegistry,
        config: JarvisConfig | None = None,
        model_service: Any = None,
        alias_resolver: AliasResolver | None = None,
        authorization_manager: AIAuthorizationManager | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._registry = tool_registry
        self._config = config
        self._model = model_service
        self._logger = logger
        pref = config.applications.preferred_browser if config else "google_chrome"
        self._aliases = alias_resolver or AliasResolver(preferred_browser=pref)
        self._selector = CandidateSelector(
            tool_registry=tool_registry,
            config=config,
            alias_resolver=self._aliases,
        )
        self._prompt_builder = PlannerPromptBuilder()
        self._generator = StructuredGenerator()
        self._validator = ProposalValidator(
            tool_registry=tool_registry,
            config=config,
            alias_resolver=self._aliases,
        )
        self._auth = authorization_manager or AIAuthorizationManager(config=config)

    @property
    def authorization_manager(self) -> AIAuthorizationManager:
        return self._auth

    def plan_request(
        self,
        *,
        user_text: str,
        request_id: str,
        session_id: str,
        allow_execution_queueing: bool = True,
        require_planner_enabled: bool = True,
        deadline: float | None = None,
        cancellation_token: threading.Event | None = None,
    ) -> dict[str, Any]:
        """Generate, strictly parse, validate, ground, and authorize a single structured AIProposal."""
        t0 = time.perf_counter()
        planner_cfg = self._config.ai.planner if self._config else None

        if cancellation_token is not None and cancellation_token.is_set():
            return {
                "ok": False,
                "status": "CANCELLED",
                "error_code": AI_EXECUTION_CANCELLED,
                "message": "Cancelled prior to planning.",
                "tool_execution_performed": False,
            }

        if require_planner_enabled and (planner_cfg is None or not planner_cfg.enabled):
            return {
                "ok": False,
                "status": "DISABLED",
                "error_code": AI_PLANNER_DISABLED,
                "message": "Structured AI planner is disabled ([ai.planner].enabled = false).",
                "tool_execution_performed": False,
            }

        # Enforce reliability-policy disabled domain/locale restrictions at runtime (Part 5.5)
        from jarvis_lite.brain.argument_parser import detect_script_locale
        from jarvis_lite.brain.evaluation.reliability_policy import is_model_route_restricted

        _loc_guess = detect_script_locale(user_text)
        _restricted, _rest_reason = is_model_route_restricted(self._config, domain="*", locale=_loc_guess)
        if _restricted:
            return {
                "ok": False,
                "status": "DISABLED",
                "error_code": AI_PLANNER_DISABLED,
                "message": _rest_reason or "Restricted by AI reliability policy.",
                "tool_execution_performed": False,
            }

        ttl = float(planner_cfg.proposal_ttl_seconds if planner_cfg else 60)
        candidates, snapshot = self._selector.select_candidates(
            user_text=user_text,
            request_id=request_id,
            ttl_seconds=ttl,
        )
        if not candidates:
            return {
                "ok": False,
                "status": "FAILED",
                "error_code": AI_CATALOG_EMPTY,
                "message": "No model-eligible operational tools matched the active configuration policy.",
                "catalog_snapshot": snapshot.to_dict(),
                "tool_execution_performed": False,
            }

        ctx_tokens = self._config.ai.runtime.context_tokens if self._config else 1024
        out_tokens = self._config.ai.generation.max_output_tokens if self._config else 128

        built_prompt_holder: dict[str, Any] = {}

        def _build_msgs(hint: str | None) -> list[dict[str, str]]:
            bp = self._prompt_builder.build_messages(
                user_text=user_text,
                candidates=candidates,
                tool_registry=self._registry,
                config=self._config,
                effective_context_tokens=ctx_tokens,
                reserved_output_tokens=out_tokens,
                retry_error_hint=hint,
            )
            built_prompt_holder["meta"] = bp
            return bp.messages

        def _syntax_and_schema_ok(raw: str) -> tuple[bool, str | None]:
            try:
                obj = parse_strict_json(
                    raw,
                    max_bytes=planner_cfg.max_response_bytes if planner_cfg else 8192,
                    max_depth=planner_cfg.max_json_depth if planner_cfg else 12,
                )
                parse_ai_proposal(obj)
                return True, None
            except Exception as exc:  # noqa: BLE001
                return False, str(exc)

        gen_report = self._generator.generate_proposal_text(
            model_service=self._model,
            request_id=request_id,
            build_prompt_fn=_build_msgs,
            candidate_tool_ids=snapshot.selected_tool_ids,
            parse_and_schema_fn=_syntax_and_schema_ok,
            max_output_tokens=out_tokens,
            max_attempts=planner_cfg.max_generation_attempts if planner_cfg else 2,
            structured_generation=planner_cfg.structured_generation if planner_cfg else True,
            require_constrained=planner_cfg.require_constrained_generation_for_execution if planner_cfg else True,
            deadline=deadline,
            cancellation_token=cancellation_token,
        )

        if not gen_report.ok:
            total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            log_planner_event(
                self._logger,
                request_id=request_id,
                event="generation_failed",
                candidate_count=len(candidates),
                model_id=self._config.ai.model_id if self._config else "",
                validation_status="INVALID",
                error_code=gen_report.error_code,
                duration_ms=total_ms,
            )
            return {
                "ok": False,
                "status": "CANCELLED" if gen_report.error_code == AI_EXECUTION_CANCELLED else "FAILED",
                "error_code": gen_report.error_code,
                "message": gen_report.message,
                "catalog_snapshot": snapshot.to_dict(),
                "generation": {
                    "attempts_used": gen_report.attempts_used,
                    "finish_reason": gen_report.finish_reason,
                    "truncated": gen_report.truncated,
                    "inference_duration_ms": gen_report.inference_duration_ms,
                },
                "tool_execution_performed": False,
            }

        # Run full 18-step independent validation
        vreport = self._validator.validate_raw_proposal(
            raw_text=gen_report.raw_text,
            user_text=user_text,
            catalog_snapshot=snapshot,
            request_id=request_id,
        )

        if not vreport.valid or vreport.proposal is None:
            total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            log_planner_event(
                self._logger,
                request_id=request_id,
                event="validation_rejected",
                candidate_count=len(candidates),
                model_id=self._config.ai.model_id if self._config else "",
                validation_status="REJECTED",
                tool_id=vreport.tool_id or "",
                error_code=vreport.error_code,
                duration_ms=total_ms,
            )
            return {
                "ok": False,
                "status": "INVALID_PROPOSAL",
                "error_code": vreport.error_code,
                "message": format_proposal_outcome_message(proposal=vreport.proposal, validation=vreport),
                "validation": vreport.to_dict(),
                "catalog_snapshot": snapshot.to_dict(),
                "generation": {
                    "attempts_used": gen_report.attempts_used,
                    "prompt_tokens": gen_report.prompt_tokens,
                    "completion_tokens": gen_report.completion_tokens,
                    "inference_duration_ms": gen_report.inference_duration_ms,
                },
                "tool_execution_performed": False,
            }

        prop = vreport.proposal
        auth_dec: AuthorizationDecision | None = None
        pending: PendingAIProposal | None = None

        if prop.kind == AIProposalKind.ACTION and allow_execution_queueing:
            defn = self._registry.get(prop.tool_id or "")
            if defn is not None:
                auth_dec, pending = self._auth.authorize_proposal(
                    session_id=session_id,
                    user_text=user_text,
                    originating_request_id=request_id,
                    validation_report=vreport,
                    tool_definition=defn,
                    catalog_snapshot=snapshot,
                    constrained_generation_verified=True,
                )
        else:
            mode = resolve_effective_execution_mode(self._config)
            auth_dec = AuthorizationDecision(
                status=AuthorizationStatus.PREVIEW_ONLY,
                allowed_to_execute=False,
                requires_confirmation=False,
                effective_mode=mode,
                message="Plan-only / non-executing proposal.",
            )

        total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        log_planner_event(
            self._logger,
            request_id=request_id,
            event="proposal_planned",
            candidate_count=len(candidates),
            model_id=self._config.ai.model_id if self._config else "",
            validation_status="VALID",
            tool_id=vreport.tool_id or prop.kind.value,
            confirmation_status=auth_dec.status.value if auth_dec else "NONE",
            duration_ms=total_ms,
        )

        msg = format_proposal_outcome_message(
            proposal=prop,
            validation=vreport,
            authorization=auth_dec,
        )
        return {
            "ok": True,
            "status": auth_dec.status.value if (prop.kind == AIProposalKind.ACTION and auth_dec) else prop.kind.value.upper(),
            "proposal": prop.to_canonical_dict(),
            "validation": vreport.to_dict(),
            "authorization": auth_dec.to_dict() if auth_dec else None,
            "pending_proposal": pending.to_dict() if pending else None,
            "catalog_snapshot": snapshot.to_dict(),
            "generation": {
                "attempts_used": gen_report.attempts_used,
                "prompt_tokens": gen_report.prompt_tokens,
                "completion_tokens": gen_report.completion_tokens,
                "inference_duration_ms": gen_report.inference_duration_ms,
                "server_rss_mb": gen_report.server_rss_mb,
                "prompt_estimated_tokens": built_prompt_holder.get("meta").estimated_prompt_tokens
                if built_prompt_holder.get("meta")
                else None,
            },
            "message": msg,
            "tool_execution_performed": False,
        }


__all__ = [
    "AIAuthorizationManager",
    "AIExecutionBridge",
    "AIProposal",
    "AIProposalKind",
    "CandidateCatalogSnapshot",
    "EffectiveExecutionMode",
    "PendingAIProposal",
    "ProposalValidationReport",
    "ProposalValidator",
    "StructuredPlannerOrchestrator",
    "inspect_planner_readiness",
]
