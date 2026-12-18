"""Centralized 9-layer ToolExecutor with permission, confirmation, serialization, and cancellation."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from jarvis_lite.core.resource_budget import take_resource_snapshot
from jarvis_lite.tools.availability import evaluate_tool_availability
from jarvis_lite.tools.context import ExecutionContext
from jarvis_lite.tools.contracts import (
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    CleanupState,
    ToolDefinition,
    ToolRequest,
    ToolRiskLevel,
)
from jarvis_lite.tools.errors import ToolError, ToolValidationError
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.schemas import (
    redact_sensitive_arguments,
    validate_tool_request,
)


class ToolExecutor:
    """Authoritative orchestrator enforcing schemas, permissions, locks, and ActionResults."""

    def __init__(
        self,
        registry: ToolRegistry,
        *,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._registry = registry
        self._clock = clock_fn
        self._op_lock = threading.Lock()
        self._active_token: threading.Event | None = None
        self._cancel_hooks: list[Callable[[], None]] = []

    @property
    def registry(self) -> ToolRegistry:
        return self._registry

    def register_cancel_hook(self, callback: Callable[[], None]) -> None:
        if callback not in self._cancel_hooks:
            self._cancel_hooks.append(callback)

    def cancel_active_operation(self) -> bool:
        """Signal active cancellation immediately without waiting for execution lock."""
        signaled = False
        tok = self._active_token
        if tok is not None:
            tok.set()
            signaled = True
        for hook in list(self._cancel_hooks):
            try:
                hook()
                signaled = True
            except Exception:  # noqa: BLE001
                pass
        return signaled

    def validate(
        self,
        request: ToolRequest,
        context: ExecutionContext,
    ) -> tuple[ToolDefinition, dict[str, Any]]:
        """Run request shape, registry lookup, argument schema, availability, and permissions."""
        if not isinstance(request, ToolRequest):
            raise ToolValidationError("Request must be a ToolRequest instance.", "INVALID_REQUEST")

        defn = self._registry.get(request.tool_id)
        if defn is None:
            raise ToolValidationError(
                f"Unknown tool identifier '{request.tool_id}'.",
                "TOOL_NOT_FOUND",
            )

        cfg = context.config_snapshot.config if context.config_snapshot is not None else None
        strict_args = cfg.tools.strict_argument_validation if (cfg is not None and hasattr(cfg, "tools")) else True
        validated_args = validate_tool_request(request, defn.input_schema, strict=strict_args)

        avail = evaluate_tool_availability(defn, cfg)
        if not avail.operational and not (request.dry_run and avail.state_label == "DISABLED" and defn.supports_dry_run):
            raise ToolError(avail.reason, avail.error_code or "CAPABILITY_UNAVAILABLE")

        deny_unk = cfg.permissions.deny_unknown_permissions if (cfg is not None and hasattr(cfg, "permissions")) else True
        perm = context.permission_service.evaluate(
            defn,
            config=cfg,
            input_source=context.input_source,
            dry_run=request.dry_run,
            deny_unknown_permissions=deny_unk,
        )
        if not perm.allowed:
            raise ToolError(perm.safe_message, perm.reason_code or "PERMISSION_DENIED")

        return defn, validated_args

    def plan_dry_run(self, request: ToolRequest, context: ExecutionContext) -> ActionResult:
        dry_req = ToolRequest(
            schema_version=request.schema_version,
            request_id=request.request_id,
            tool_id=request.tool_id,
            arguments=request.arguments,
            dry_run=True,
            requested_timeout_ms=request.requested_timeout_ms,
            confirmation_reference=request.confirmation_reference,
        )
        return self.execute(dry_req, context)

    def execute(self, request: ToolRequest, context: ExecutionContext) -> ActionResult:
        t0 = self._clock()

        def _ms() -> float:
            return round((self._clock() - t0) * 1000.0, 2)

        # Layer 0: Immediate cancellation before validation
        if context.cancellation_token.is_set():
            return ActionResult(
                request_id=getattr(request, "request_id", ""),
                tool_id=getattr(request, "tool_id", "unknown"),
                status=ActionResultStatus.CANCELLED,
                outcome=ActionOutcome.CANCELLED,
                safe_message="Tool execution cancelled before validation.",
                verification={"method": "NOT_EXECUTED", "verified": False},
                error_code="CANCELLED",
                duration_ms=_ms(),
            )

        # Layers 1..6: Request shape, lookup, strict arguments, availability, permission policy
        try:
            defn, validated_args = self.validate(request, context)
        except ToolError as exc:
            tid = request.tool_id if isinstance(request, ToolRequest) else "unknown"
            rid = request.request_id if isinstance(request, ToolRequest) else ""
            st = (
                ActionResultStatus.NEEDS_CONFIRMATION
                if exc.error_code == "CONFIRMATION_REQUIRED"
                else ActionResultStatus.FAILED
            )
            out_map = {
                "TOOL_NOT_FOUND": ActionOutcome.FAILED,
                "FEATURE_DISABLED": ActionOutcome.FEATURE_DISABLED,
                "DEPENDENCY_MISSING": ActionOutcome.UNSUPPORTED,
                "UNSUPPORTED_PLATFORM": ActionOutcome.UNSUPPORTED,
                "CAPABILITY_UNAVAILABLE": ActionOutcome.UNSUPPORTED,
                "NOT_IMPLEMENTED": ActionOutcome.UNSUPPORTED,
                "PERMISSION_DENIED": ActionOutcome.PERMISSION_DENIED,
                "CONFIRMATION_REQUIRED": ActionOutcome.FAILED,
                "UNSAFE_OPERATION": ActionOutcome.PERMISSION_DENIED,
                "INVALID_ARGUMENT": ActionOutcome.INVALID_ARGUMENT,
                "UNKNOWN_ARGUMENT": ActionOutcome.INVALID_ARGUMENT,
                "MISSING_ARGUMENT": ActionOutcome.INVALID_ARGUMENT,
                "INVALID_SCHEMA": ActionOutcome.INVALID_ARGUMENT,
                "INVALID_REQUEST": ActionOutcome.INVALID_ARGUMENT,
            }
            context.logger.info("tool=%s status=failed error=%s", tid, exc.error_code)
            return ActionResult(
                request_id=rid,
                tool_id=tid,
                status=st,
                outcome=out_map.get(exc.error_code, ActionOutcome.FAILED),
                safe_message=str(exc),
                verification={"method": "NOT_EXECUTED", "verified": False},
                error_code=exc.error_code,
                duration_ms=_ms(),
            )

        # Layer 7: Dry-run short-circuit when tool supports non-mutating validation
        if request.dry_run and not defn.supports_dry_run:
            return ActionResult(
                request_id=request.request_id,
                tool_id=defn.tool_id,
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.UNSUPPORTED,
                safe_message=f"Tool '{defn.tool_id}' does not support dry-run preview.",
                verification={"method": "NOT_EXECUTED", "verified": False},
                error_code="CAPABILITY_UNAVAILABLE",
                duration_ms=_ms(),
            )

        # Layer 8: Resource admission (lightweight budget check for process launches)
        if not request.dry_run and context.resource_manager is not None and defn.resource_requirements.starts_external_process:
            snap = take_resource_snapshot()
            adm = context.resource_manager.evaluate_operation(
                defn.resource_requirements.workload,
                estimated_ram_mb=None,
                snapshot=snap,
            )
            if adm.decision == "REJECTED":
                return ActionResult(
                    request_id=request.request_id,
                    tool_id=defn.tool_id,
                    status=ActionResultStatus.FAILED,
                    outcome=ActionOutcome.FAILED,
                    safe_message="; ".join(adm.reasons) or "Insufficient system resources for operation.",
                    observed_state={"resource_admission": adm.to_dict()},
                    verification={"method": "NOT_EXECUTED", "verified": False},
                    error_code="RESOURCE_INSUFFICIENT",
                    duration_ms=_ms(),
                )

        # Layer 9: Bounded monotonic deadline & non-blocking lock for conflicting desktop operations
        cfg = context.config_snapshot.config if context.config_snapshot is not None else None
        hard_max = float(cfg.tools.max_timeout_seconds) if (cfg is not None and hasattr(cfg, "tools")) else defn.timeout_policy.max_seconds
        timeout_sec = defn.timeout_policy.default_seconds
        if request.requested_timeout_ms is not None:
            timeout_sec = min(request.requested_timeout_ms / 1000.0, defn.timeout_policy.max_seconds, hard_max)
        timeout_sec = min(timeout_sec, hard_max)
        deadline = self._clock() + max(0.05, timeout_sec)
        context.deadline_monotonic = deadline

        needs_lock = (
            defn.tool_id != "automation.stop"
            and not defn.resource_requirements.manages_own_orchestration_lock
            and (
                defn.resource_requirements.requires_exclusive_input
                or defn.risk_level != ToolRiskLevel.READ_ONLY
            )
            and not request.dry_run
        )

        # Wait up to 0.05s; reject concurrent overlapping mutations without deadlocking emergency stop
        acquired = False
        if needs_lock:
            acquired = self._op_lock.acquire(timeout=0.05)
            if not acquired:
                return ActionResult(
                    request_id=request.request_id,
                    tool_id=defn.tool_id,
                    status=ActionResultStatus.FAILED,
                    outcome=ActionOutcome.FAILED,
                    safe_message="Another desktop automation operation is already running.",
                    verification={"method": "NOT_EXECUTED", "verified": False},
                    error_code="EXECUTION_BUSY",
                    duration_ms=_ms(),
                )

        sanitized_req = ToolRequest(
            schema_version=request.schema_version,
            request_id=request.request_id,
            tool_id=defn.tool_id,
            arguments=validated_args,
            dry_run=request.dry_run,
            requested_timeout_ms=request.requested_timeout_ms,
            confirmation_reference=request.confirmation_reference,
        )

        try:
            if context.cancellation_token.is_set():
                return ActionResult(
                    request_id=request.request_id,
                    tool_id=defn.tool_id,
                    status=ActionResultStatus.CANCELLED,
                    outcome=ActionOutcome.CANCELLED,
                    safe_message="Operation cancelled immediately before handler execution.",
                    verification={"method": "NOT_EXECUTED", "verified": False},
                    error_code="CANCELLED",
                    duration_ms=_ms(),
                )
            if self._clock() > deadline:
                return ActionResult(
                    request_id=request.request_id,
                    tool_id=defn.tool_id,
                    status=ActionResultStatus.FAILED,
                    outcome=ActionOutcome.TIMEOUT,
                    safe_message="Execution deadline expired before handler invocation.",
                    verification={"method": "NOT_EXECUTED", "verified": False},
                    error_code="TIMEOUT",
                    duration_ms=_ms(),
                )

            if defn.tool_id != "automation.stop":
                self._active_token = context.cancellation_token
            if isinstance(context.services, dict):
                context.services.setdefault("tool_executor", self)
                context.services.setdefault("tool_registry", self._registry)

            res = defn.handler(sanitized_req, context)
            final = ActionResult(
                schema_version=res.schema_version,
                request_id=request.request_id,
                tool_id=defn.tool_id,
                status=res.status,
                outcome=res.outcome,
                safe_message=res.safe_message,
                observed_state=res.observed_state,
                verification=res.verification,
                evidence=res.evidence,
                error_code=res.error_code,
                duration_ms=_ms(),
                warnings=list(res.warnings),
                side_effect_possible=res.side_effect_possible,
                cleanup_status=res.cleanup_status,
                confirmation_reference=res.confirmation_reference,
            )
            redacted = redact_sensitive_arguments(defn.input_schema, validated_args)
            context.logger.info(
                "tool=%s source=%s status=%s outcome=%s args=%s duration_ms=%s",
                defn.tool_id,
                context.input_source.value,
                final.status.value,
                final.outcome.value,
                list(redacted.keys()),
                final.duration_ms,
            )
            return final
        except ToolError as exc:
            context.logger.warning("tool=%s status=failed code=%s", defn.tool_id, exc.error_code)
            return ActionResult(
                request_id=request.request_id,
                tool_id=defn.tool_id,
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.PERMISSION_DENIED if "CONFIRMATION" in exc.error_code or "PERMISSION" in exc.error_code else ActionOutcome.FAILED,
                safe_message=str(exc),
                verification={"method": defn.verification_policy.method, "verified": False},
                error_code=exc.error_code,
                duration_ms=_ms(),
            )
        except Exception as exc:  # noqa: BLE001
            context.logger.error("tool=%s status=failed err=%s", defn.tool_id, type(exc).__name__)
            return ActionResult(
                request_id=request.request_id,
                tool_id=defn.tool_id,
                status=ActionResultStatus.FAILED,
                outcome=ActionOutcome.FAILED,
                safe_message=f"Tool '{defn.tool_id}' encountered an internal error ({type(exc).__name__}).",
                verification={"method": defn.verification_policy.method, "verified": False},
                error_code="INTERNAL_ERROR",
                cleanup_status=CleanupState.NOT_NEEDED,
                duration_ms=_ms(),
            )
        finally:
            if defn.tool_id != "automation.stop":
                self._active_token = None
            if acquired:
                self._op_lock.release()
