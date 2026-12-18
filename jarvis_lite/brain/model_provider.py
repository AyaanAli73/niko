"""PlannerProvider integration connecting local llama.cpp preview inference safely to BrainRouter."""

from __future__ import annotations

import threading
from typing import Any

from jarvis_lite.brain.fallback import NullPlannerProvider, PlannerProvider, PlannerStatus
from jarvis_lite.brain.local_model.errors import MODEL_DISABLED
from jarvis_lite.brain.local_model.inference_service import LocalModelService
from jarvis_lite.brain.local_model.models import (
    GenerationMode,
    InferenceRequest,
    InferenceResult,
    ModelLifecycleState,
)
from jarvis_lite.brain.models import (
    RouteType,
    RoutingDecision,
    RoutingDecisionStatus,
    RoutingRequest,
)


class LlamaCppLocalProvider(PlannerProvider):
    """Managed local inference provider keeping Part 5.2 outputs strictly preview-only."""

    def __init__(self, service: LocalModelService) -> None:
        self._service = service

    @property
    def provider_id(self) -> str:
        return "llama_cpp"

    @property
    def service(self) -> LocalModelService:
        return self._service

    def is_available(self) -> bool:
        st = self._service.inspect_status(verify_assets=False)
        flags = st.get("flags", {})
        return bool(flags.get("CONFIGURED") and flags.get("AVAILABLE"))

    def get_status(self, *, verify_assets: bool = False) -> dict[str, Any]:
        return self._service.inspect_status(verify_assets=verify_assets)

    def status(self) -> PlannerStatus:
        st = self._service.inspect_status(verify_assets=False)
        flags = st.get("flags", {})
        avail = bool(flags.get("AVAILABLE"))
        cfg = bool(flags.get("CONFIGURED"))
        if not cfg:
            label = "DISABLED"
        elif flags.get("OPERATIONALLY_VERIFIED"):
            label = "HEALTHY"
        elif avail:
            label = "AVAILABLE"
        else:
            label = "NOT_CONFIGURED"
        return PlannerStatus(
            provider_id="llama_cpp",
            implemented=True,
            available=avail and cfg,
            status_label=label,
            message=f"state={st['state']}, assets={avail}, operationally_verified={flags.get('OPERATIONALLY_VERIFIED', False)}",
        )

    def load(self, *, allow_when_disabled: bool = False, cancellation_token: threading.Event | None = None) -> dict[str, Any]:
        return self._service.load(
            allow_when_disabled=allow_when_disabled,
            cancellation_token=cancellation_token,
        )

    def generate(
        self,
        request: InferenceRequest,
        *,
        allow_when_disabled: bool = False,
    ) -> InferenceResult:
        return self._service.generate(request, allow_when_disabled=allow_when_disabled)

    def propose(
        self,
        request: RoutingRequest,
        context: Any = None,
        deadline: float | None = None,
    ) -> RoutingDecision | None:
        """Run bounded preview-only inference for explicitly authorized unresolved requests."""
        if not self.is_available():
            return None

        cancel_tok = getattr(context, "cancellation_token", None)
        inf_req = InferenceRequest(
            request_id=request.request_id,
            input_text=request.original_text,
            generation_mode=GenerationMode.CHAT_PREVIEW,
            locale_hint=request.locale_hint,
            deadline=deadline,
            cancellation_token=cancel_tok,
        )
        res = self._service.generate(inf_req)
        if res.status == "DISABLED":
            return None
        if res.status == "CANCELLED":
            return RoutingDecision(
                request_id=request.request_id,
                status=RoutingDecisionStatus.CANCELLED,
                route_type=RouteType.NO_ACTION,
                error_code=res.error_code or "MODEL_CANCELLED",
                message=res.message,
                executed=False,
            )
        if res.status != "OK":
            return RoutingDecision(
                request_id=request.request_id,
                status=RoutingDecisionStatus.FALLBACK_REQUIRED,
                route_type=RouteType.FUTURE_LOCAL_MODEL,
                error_code=res.error_code or MODEL_DISABLED,
                message=res.message or "Sir, local AI model abhi available nahi hai. Basic desktop commands working hain.",
                executed=False,
            )

        # Strict Part 5.2 boundary: model output NEVER populates tool_proposal or executes actions
        return RoutingDecision(
            request_id=request.request_id,
            status=RoutingDecisionStatus.FALLBACK_REQUIRED,
            route_type=RouteType.FUTURE_LOCAL_MODEL,
            matched_rule_id="local_model_preview",
            tool_proposal=None,
            warnings=res.warnings + ("Local AI preview output is untrusted; autonomous execution disabled in Part 5.2.",),
            error_code=None,
            message=res.generated_text,
            duration_ms=res.inference_duration_ms,
            executed=False,
        )

    def cancel(self, request_id: str) -> bool:
        return self._service.cancel(request_id)

    def unload(self) -> tuple[bool, str | None]:
        return self._service.unload()

    def shutdown(self) -> tuple[bool, str | None]:
        return self._service.shutdown()


__all__ = ["LlamaCppLocalProvider", "ModelLifecycleState", "NullPlannerProvider"]
