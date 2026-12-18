"""Command application service coordinating normalization, parsing, routing, and execution."""

from __future__ import annotations

import logging
import threading
from typing import Any

from jarvis_lite.brain.models import (
    RoutingDecision,
    RoutingDecisionStatus,
    RoutingRequest,
)
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.commands.errors import CommandInputError
from jarvis_lite.commands.executor import CommandExecutor
from jarvis_lite.commands.models import (
    CommandContext,
    CommandRequest,
    CommandResult,
    CommandResultStatus,
    InputSource,
    ParsedCommand,
    RoutingStatus,
)
from jarvis_lite.commands.normalizer import DEFAULT_MAX_INPUT_LENGTH, normalize_input
from jarvis_lite.commands.parser import parse_command
from jarvis_lite.commands.registry import CommandRegistry
from jarvis_lite.commands.router import CommandRouter
from jarvis_lite.commands.tool_adapter import execute_tool_request_from_command
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.contracts import ToolRequest
from jarvis_lite.tools.registry import ToolRegistry


class CommandService:
    """UI-independent command processing service."""

    def __init__(
        self,
        *,
        registry: CommandRegistry,
        config_manager: Any,
        session_manager: Any,
        logger: logging.Logger,
        suggestion_limit: int = 3,
        max_input_length: int = DEFAULT_MAX_INPUT_LENGTH,
        initial_services: dict[str, Any] | None = None,
        brain_router: BrainRouter | None = None,
    ) -> None:
        self._registry = registry
        self._config_manager = config_manager
        self._session_manager = session_manager
        self._logger = logger
        self._router = CommandRouter(registry, suggestion_limit=suggestion_limit)
        self._executor = CommandExecutor()
        self._max_input_length = max_input_length
        self._services: dict[str, Any] = dict(initial_services) if initial_services else {}
        self._services.setdefault("command_service", self)
        self._brain_router = brain_router

    @property
    def registry(self) -> CommandRegistry:
        return self._registry

    @property
    def brain_router(self) -> BrainRouter:
        if self._brain_router is None:
            treg = self._services.get("tool_registry")
            if not isinstance(treg, ToolRegistry):
                treg = ToolRegistry()
                register_builtin_tools(treg, finalize=True)
                self._services["tool_registry"] = treg
            cfg = None
            proj_root = None
            try:
                cfg = self._config_manager.get_config()
                proj_root = self._config_manager.get_paths().project_root
            except Exception:  # noqa: BLE001
                pass
            self._brain_router = BrainRouter(
                tool_registry=treg,
                command_registry=self._registry,
                config=cfg,
                project_root=proj_root,
                logger=self._logger,
            )
            self._services.setdefault("brain_router", self._brain_router)
        return self._brain_router

    def route_only(
        self,
        raw_text: str,
        *,
        input_source: InputSource = InputSource.CLI_ONESHOT,
        dry_run: bool = False,
        cancellation_token: threading.Event | None = None,
        allow_planner_fallback: bool = True,
    ) -> RoutingDecision:
        """Route input via BrainRouter without executing any side-effecting handler."""
        cfg = self._config_manager.get_config()
        req = RoutingRequest(
            original_text=raw_text,
            input_source=input_source.value,
            locale_hint=cfg.application.language,
            dry_run=dry_run,
        )
        ctx = CommandContext(
            request=CommandRequest(
                original_text=raw_text,
                input_source=input_source,
                session_id=self._session_manager.session_id,
                locale=cfg.application.language,
                request_id=req.request_id,
            ),
            config_manager=self._config_manager,
            session_manager=self._session_manager,
            registry=self._registry,
            logger=self._logger,
            cancellation_token=cancellation_token or threading.Event(),
            services=self._services,
        )
        return self.brain_router.route(req, ctx, allow_planner_fallback=allow_planner_fallback)

    def plan_only(
        self,
        raw_text: str,
        *,
        input_source: InputSource = InputSource.CLI_ONESHOT,
        cancellation_token: threading.Event | None = None,
    ) -> dict[str, Any]:
        """Run fast-path routing first, then structured Part 5.3 proposal planning without executing tools."""
        cfg = self._config_manager.get_config()
        req = RoutingRequest(
            original_text=raw_text,
            input_source=input_source.value,
            locale_hint=cfg.application.language,
            dry_run=True,
        )
        ctx = CommandContext(
            request=CommandRequest(
                original_text=raw_text,
                input_source=input_source,
                session_id=self._session_manager.session_id,
                locale=cfg.application.language,
                request_id=req.request_id,
            ),
            config_manager=self._config_manager,
            session_manager=self._session_manager,
            registry=self._registry,
            logger=self._logger,
            cancellation_token=cancellation_token or threading.Event(),
            services=self._services,
        )
        return self.brain_router.plan_with_model(
            req,
            ctx,
            allow_execution_queueing=False,
            require_planner_enabled=False,
        )

    def model_preview_only(
        self,
        raw_text: str,
        *,
        input_source: InputSource = InputSource.CLI_ONESHOT,
        cancellation_token: threading.Event | None = None,
    ) -> dict[str, Any]:
        """Run fast-path routing first, invoking bounded preview-only local model generation only when unresolved."""
        cfg = self._config_manager.get_config()
        req = RoutingRequest(
            original_text=raw_text,
            input_source=input_source.value,
            locale_hint=cfg.application.language,
            dry_run=True,
        )
        ctx = CommandContext(
            request=CommandRequest(
                original_text=raw_text,
                input_source=input_source,
                session_id=self._session_manager.session_id,
                locale=cfg.application.language,
                request_id=req.request_id,
            ),
            config_manager=self._config_manager,
            session_manager=self._session_manager,
            registry=self._registry,
            logger=self._logger,
            cancellation_token=cancellation_token or threading.Event(),
            services=self._services,
        )
        return self.brain_router.preview_with_model(req, ctx)

    def execute_decision(
        self,
        decision: RoutingDecision,
        *,
        raw_text: str = "",
        input_source: InputSource = InputSource.CLI_INTERACTIVE,
        cancellation_token: threading.Event | None = None,
    ) -> CommandResult:
        """Validate and execute a MATCHED RoutingDecision via ToolExecutor or CommandExecutor."""
        cfg = self._config_manager.get_config()
        if decision.status == RoutingDecisionStatus.CANCELLED:
            res = CommandResult(
                request_id=decision.request_id,
                command_id=None,
                status=CommandResultStatus.CANCELLED,
                message=decision.message or "Operation cancelled.",
                error_code=decision.error_code or "CANCELLED",
            )
            self._session_manager.record_result(None, res.status.value)
            return res

        if decision.status in {
            RoutingDecisionStatus.NEGATED,
            RoutingDecisionStatus.INVALID_ARGUMENT,
        }:
            res = CommandResult(
                request_id=decision.request_id,
                command_id=decision.existing_command_id,
                status=CommandResultStatus.INVALID_INPUT,
                message=decision.message,
                error_code=decision.error_code,
            )
            self._session_manager.record_result(res.command_id, res.status.value)
            return res

        if decision.status in {
            RoutingDecisionStatus.CLARIFICATION_REQUIRED,
            RoutingDecisionStatus.AMBIGUOUS,
        }:
            res = CommandResult(
                request_id=decision.request_id,
                command_id=decision.intent_id,
                status=CommandResultStatus.INVALID_INPUT,
                message=decision.message,
                data={"clarification": decision.clarification.to_dict() if decision.clarification else None},
                error_code=decision.error_code or "CLARIFICATION_REQUIRED",
            )
            self._session_manager.record_result(None, res.status.value)
            return res

        if decision.status == RoutingDecisionStatus.FEATURE_UNAVAILABLE:
            res = CommandResult(
                request_id=decision.request_id,
                command_id=decision.existing_command_id or decision.intent_id,
                status=CommandResultStatus.NOT_AVAILABLE,
                message=decision.message,
                error_code=decision.error_code or "FEATURE_DISABLED",
            )
            self._session_manager.record_result(res.command_id, res.status.value)
            return res

        if decision.status == RoutingDecisionStatus.UNSUPPORTED:
            st = (
                CommandResultStatus.INVALID_INPUT
                if decision.error_code == "COMPOUND_COMMAND_UNSUPPORTED"
                else CommandResultStatus.NOT_AVAILABLE
            )
            res = CommandResult(
                request_id=decision.request_id,
                command_id=None,
                status=st,
                message=decision.message,
                error_code=decision.error_code,
            )
            self._session_manager.record_result(None, res.status.value)
            return res

        if decision.status == RoutingDecisionStatus.FALLBACK_REQUIRED:
            if decision.matched_rule_id == "local_model_preview" and decision.error_code is None:
                res = CommandResult(
                    request_id=decision.request_id,
                    command_id="ai.preview",
                    status=CommandResultStatus.SUCCESS,
                    message=decision.message,
                    data={
                        "preview_only": True,
                        "tool_execution_performed": False,
                        "route_type": decision.route_type.value,
                        "warnings": list(decision.warnings),
                    },
                    duration_ms=decision.duration_ms,
                )
                self._session_manager.record_result("ai.preview", res.status.value)
                return res
            res = CommandResult(
                request_id=decision.request_id,
                command_id=None,
                status=CommandResultStatus.UNKNOWN_COMMAND,
                message=decision.message,
                data={
                    "suggestions": list(decision.suggestions),
                    "planner_available": self.brain_router.planner_provider.is_available(),
                    "route_type": decision.route_type.value,
                },
                error_code=decision.error_code or "LOCAL_AI_UNAVAILABLE",
            )
            self._session_manager.record_result(None, res.status.value)
            return res

        ctx = CommandContext(
            request=CommandRequest(
                original_text=raw_text,
                normalized_text=raw_text.strip(),
                input_source=input_source,
                session_id=self._session_manager.session_id,
                locale=cfg.application.language,
                request_id=decision.request_id,
            ),
            config_manager=self._config_manager,
            session_manager=self._session_manager,
            registry=self._registry,
            logger=self._logger,
            cancellation_token=cancellation_token or threading.Event(),
            services=self._services,
        )

        if decision.tool_proposal is not None:
            t_req = ToolRequest(
                request_id=decision.request_id,
                tool_id=decision.tool_proposal.tool_id,
                arguments=dict(decision.tool_proposal.arguments),
                dry_run=decision.tool_proposal.dry_run,
            )
            res = execute_tool_request_from_command(ctx, decision.tool_proposal.tool_id, t_req)
            self._session_manager.record_result(res.command_id, res.status.value)
            return res

        if decision.existing_command_id is not None:
            defn = self._registry.get(decision.existing_command_id)
            if defn is not None:
                parsed = ParsedCommand(
                    raw_text=raw_text,
                    normalized_text=raw_text.strip(),
                    matched_phrase=decision.existing_command_id,
                    positional_args=decision.existing_command_args,
                    flags=decision.existing_command_flags,
                )
                res = self._executor.execute(defn, parsed, ctx)
                self._session_manager.record_result(res.command_id, res.status.value)
                return res

        return CommandResult(
            request_id=decision.request_id,
            command_id=None,
            status=CommandResultStatus.UNKNOWN_COMMAND,
            message=decision.message or "No executable action proposed.",
            error_code=decision.error_code or "UNKNOWN_COMMAND",
        )

    def process_text(
        self,
        raw_text: str,
        *,
        input_source: InputSource = InputSource.CLI_INTERACTIVE,
        cancellation_token: threading.Event | None = None,
    ) -> CommandResult:
        """Process a single raw command string through the full pipeline."""
        cfg = self._config_manager.get_config()
        request = CommandRequest(
            original_text=raw_text,
            input_source=input_source,
            session_id=self._session_manager.session_id,
            locale=cfg.application.language,
        )

        if isinstance(raw_text, str) and raw_text.strip().startswith("{") and raw_text.strip().endswith("}"):
            decision = self.route_only(
                raw_text,
                input_source=input_source,
                cancellation_token=cancellation_token,
            )
            return self.execute_decision(
                decision,
                raw_text=raw_text,
                input_source=input_source,
                cancellation_token=cancellation_token,
            )

        try:
            normalized = normalize_input(raw_text, max_length=self._max_input_length)
        except CommandInputError as exc:
            result = CommandResult(
                request_id=request.request_id,
                command_id=None,
                status=CommandResultStatus.INVALID_INPUT,
                message=str(exc),
                error_code=exc.error_code,
                duration_ms=0.0,
            )
            self._session_manager.record_result(None, result.status.value)
            return result

        parsed = parse_command(
            raw_text,
            normalized,
            self._registry.all_matchable_phrases(),
        )

        # Enforce Part 5.1 BrainRouter safety & clarity gates when legacy parser matched generic 'open'/'set volume' or nothing
        if (
            cfg.brain.router.enabled
            and not parsed.is_negated
            and not parsed.is_compound
            and parsed.matched_phrase in {"", "open", "set volume"}
        ):
            pre_dec = self.route_only(
                raw_text,
                input_source=input_source,
                cancellation_token=cancellation_token,
                allow_planner_fallback=False,
            )
            if (
                pre_dec.status in {RoutingDecisionStatus.NEGATED, RoutingDecisionStatus.CLARIFICATION_REQUIRED, RoutingDecisionStatus.AMBIGUOUS}
                or (pre_dec.status == RoutingDecisionStatus.UNSUPPORTED and pre_dec.error_code == "COMPOUND_COMMAND_UNSUPPORTED")
                or (pre_dec.status == RoutingDecisionStatus.INVALID_ARGUMENT and pre_dec.error_code in {"UNSAFE_APPLICATION_TARGET", "NUMERIC_OUT_OF_RANGE", "TOOL_NOT_FOUND"})
            ):
                return self.execute_decision(
                    pre_dec,
                    raw_text=raw_text,
                    input_source=input_source,
                    cancellation_token=cancellation_token,
                )

        routing = self._router.route(parsed)

        if routing.status == RoutingStatus.INVALID:
            result = CommandResult(
                request_id=request.request_id,
                command_id=None,
                status=CommandResultStatus.INVALID_INPUT,
                message=routing.message,
                error_code=routing.error_code,
                duration_ms=0.0,
            )
            self._session_manager.record_result(None, result.status.value)
            return result

        if routing.status == RoutingStatus.UNAVAILABLE and routing.definition is not None:
            result = CommandResult(
                request_id=request.request_id,
                command_id=routing.definition.command_id,
                status=CommandResultStatus.NOT_IMPLEMENTED,
                message=routing.message,
                data={"planned_phase": routing.definition.introduced_in_phase},
                error_code=routing.error_code,
                duration_ms=0.0,
            )
            self._session_manager.record_result(
                routing.definition.command_id, result.status.value
            )
            return result

        if routing.status == RoutingStatus.UNKNOWN or routing.definition is None:
            if cfg.brain.router.enabled:
                planner_on = cfg.ai.enabled and cfg.ai.planner.enabled
                decision = self.route_only(
                    raw_text,
                    input_source=input_source,
                    cancellation_token=cancellation_token,
                    allow_planner_fallback=False,
                )
                if planner_on and decision.status == RoutingDecisionStatus.FALLBACK_REQUIRED:
                    plan_ctx = CommandContext(
                        request=CommandRequest(
                            original_text=raw_text,
                            normalized_text=normalized,
                            input_source=input_source,
                            session_id=self._session_manager.session_id,
                            locale=cfg.application.language,
                            request_id=decision.request_id,
                        ),
                        config_manager=self._config_manager,
                        session_manager=self._session_manager,
                        registry=self._registry,
                        logger=self._logger,
                        cancellation_token=cancellation_token or threading.Event(),
                        services=self._services,
                    )
                    plan_wrap = self.brain_router.plan_with_model(
                        raw_text,
                        plan_ctx,
                        allow_execution_queueing=True,
                        require_planner_enabled=True,
                    )
                    pr = plan_wrap.get("planner_result") or {}
                    p_status = str(pr.get("status", "FAILED"))
                    if p_status == "CONFIRMATION_REQUIRED":
                        res_st = CommandResultStatus.REQUIRES_CONFIRMATION
                    elif pr.get("ok") or p_status in {"ANSWER", "CLARIFICATION", "UNSUPPORTED", "PREVIEW_ONLY"}:
                        res_st = CommandResultStatus.SUCCESS if p_status != "UNSUPPORTED" else CommandResultStatus.NOT_AVAILABLE
                    elif p_status == "CANCELLED":
                        res_st = CommandResultStatus.CANCELLED
                    else:
                        res_st = CommandResultStatus.INVALID_INPUT
                    planned_res = CommandResult(
                        request_id=decision.request_id,
                        command_id="ai.planner",
                        status=res_st,
                        message=str(pr.get("message", "Structured planning completed.")),
                        data=pr,
                        error_code=pr.get("error_code"),
                    )
                    self._session_manager.record_result("ai.planner", planned_res.status.value)
                    return planned_res
                if decision.status != RoutingDecisionStatus.FALLBACK_REQUIRED:
                    return self.execute_decision(
                        decision,
                        raw_text=raw_text,
                        input_source=input_source,
                        cancellation_token=cancellation_token,
                    )
            result = CommandResult(
                request_id=request.request_id,
                command_id=None,
                status=CommandResultStatus.UNKNOWN_COMMAND,
                message=routing.message,
                data={"suggestions": list(routing.suggestions)},
                error_code=routing.error_code,
                duration_ms=0.0,
            )
            self._session_manager.record_result(None, result.status.value)
            return result

        ctx = CommandContext(
            request=CommandRequest(
                original_text=raw_text,
                normalized_text=normalized,
                input_source=input_source,
                session_id=self._session_manager.session_id,
                locale=cfg.application.language,
                request_id=request.request_id,
                created_at=request.created_at,
            ),
            config_manager=self._config_manager,
            session_manager=self._session_manager,
            registry=self._registry,
            logger=self._logger,
            cancellation_token=cancellation_token or threading.Event(),
            services=self._services,
        )
        result = self._executor.execute(routing.definition, parsed, ctx)
        self._session_manager.record_result(result.command_id, result.status.value)
        return result
