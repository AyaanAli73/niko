"""Central ContextManager coordinating classification, freshness, resolution & reset (Part 9.3)."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from niko.agent.context.clarification import ContextClarificationManager
from niko.agent.context.classifier import classify_followup_intent
from niko.agent.context.freshness import ContextFreshnessValidator
from niko.agent.context.models import (
    ContextResolutionResult,
    ContextResolutionStatus,
    FollowUpCategory,
)
from niko.agent.context.publisher import ContextPublisher
from niko.agent.context.resolver import (
    DeterministicContextResolver,
    OptionalQwenContextResolver,
)
from niko.agent.context.store import ShortTermContextStore
from niko.config.schema import NikoConfig


class ContextManager:
    """Authoritative coordinator for Part 9.3 short-term conversational context."""

    def __init__(
        self,
        *,
        config: NikoConfig,
        model_service: Any = None,
        browser_page_probe: Callable[[str, str], tuple[bool, str]] | None = None,
        window_probe: Callable[[str, str], tuple[bool, str]] | None = None,
        clock: Callable[[], float] = time.monotonic,
        logger: logging.Logger | None = None,
    ) -> None:
        self._config = config
        self._clock = clock
        self._logger = logger or logging.getLogger("niko.agent.context")
        c_cfg = config.agent.context

        self._store = ShortTermContextStore(
            ttl_seconds=float(c_cfg.ttl_seconds),
            max_lifetime_seconds=float(c_cfg.max_lifetime_seconds),
            max_context_records=int(c_cfg.max_context_records),
            max_result_sets=int(c_cfg.max_result_sets),
            max_results_per_set=int(c_cfg.max_results_per_set),
            max_context_bytes=int(c_cfg.max_context_bytes),
            clock=clock,
        )
        self._freshness = ContextFreshnessValidator(
            clock=clock,
            browser_page_probe=browser_page_probe,
            window_probe=window_probe,
        )
        self._clarification = ContextClarificationManager(
            timeout_seconds=float(c_cfg.clarification.timeout_seconds),
            clock=clock,
        )
        self._deterministic = DeterministicContextResolver(freshness=self._freshness)
        self._qwen = OptionalQwenContextResolver(config=config, model_service=model_service)
        self._publisher = ContextPublisher(
            store=self._store,
            ttl_seconds=float(c_cfg.ttl_seconds),
            max_lifetime_seconds=float(c_cfg.max_lifetime_seconds),
            max_label_chars=int(c_cfg.max_label_chars),
            clock=clock,
        )
        self._events: list[str] = []

    @property
    def store(self) -> ShortTermContextStore:
        return self._store

    @property
    def publisher(self) -> ContextPublisher:
        return self._publisher

    @property
    def recent_events(self) -> tuple[str, ...]:
        return tuple(self._events[-50:])

    def _emit(self, event_name: str) -> None:
        self._events.append(event_name)
        if len(self._events) > 200:
            self._events = self._events[-100:]
        self._logger.debug("[CONTEXT] %s", event_name)

    def clear_context(self) -> int:
        cleared = self._store.clear_all()
        self._emit("CONTEXT_CLEARED")
        return cleared

    def resolve_user_input(
        self,
        user_text: str,
        *,
        job_id: str = "preview",
        cancel_requested: bool = False,
    ) -> ContextResolutionResult:
        if cancel_requested:
            self._emit("CONTEXT_RESOLUTION_CANCELLED")
            return ContextResolutionResult(
                resolution_status=ContextResolutionStatus.CANCELLED,
                source="none",
                diagnostic_message="Context resolution cancelled.",
            )

        if not self._config.agent.context.enabled:
            return ContextResolutionResult(
                resolution_status=ContextResolutionStatus.RESOLVED,
                source="none",
                grounded_instruction=user_text,
                diagnostic_message="Context disabled; passing independent instruction.",
            )

        active_clr = self._store.get_active_clarification()
        parsed = classify_followup_intent(user_text, active_clarification=active_clr)

        if parsed.category == FollowUpCategory.CONTEXT_RESET:
            self.clear_context()
            return ContextResolutionResult(
                resolution_status=ContextResolutionStatus.RESOLVED,
                source="deterministic",
                grounded_instruction="__CONTEXT_CLEARED__",
                diagnostic_message="Ho gaya, pichla context clear kar diya.",
            )

        if parsed.category == FollowUpCategory.INDEPENDENT_COMMAND:
            return ContextResolutionResult(
                resolution_status=ContextResolutionStatus.RESOLVED,
                source="deterministic",
                grounded_instruction=user_text,
                diagnostic_message="Independent command; no context lookup needed.",
            )

        if parsed.category == FollowUpCategory.CLARIFICATION_RESPONSE and active_clr is not None:
            ok, msg = self._clarification.validate_response(
                active_clr,
                response_text=user_text,
                current_generation=self._store.generation,
            )
            if not ok:
                self._store.set_clarification(None)
                return ContextResolutionResult(
                    resolution_status=ContextResolutionStatus.AMBIGUOUS,
                    source="deterministic",
                    clarification_question=active_clr.question,
                    diagnostic_message=msg,
                )

        self._emit("CONTEXT_RESOLUTION_STARTED")
        result_sets = self._store.get_active_result_sets()
        records = self._store.get_active_records()
        latest_sel = self._store.get_latest_selection()

        res = self._deterministic.resolve(
            parsed=parsed,
            result_sets=result_sets,
            records=records,
            latest_selection=latest_sel,
        )
        if res.resolution_status == ContextResolutionStatus.RESOLVED:
            self._emit("CONTEXT_RESOLVED")
            self._store.set_clarification(None)
            return res

        # Only invoke optional Qwen semantic resolver when deterministic resolver could not interpret
        # a semantic/deictic reference (never overwrite explicit deterministic clarifications).
        if (
            res.resolution_status == ContextResolutionStatus.AMBIGUOUS
            and parsed.category == FollowUpCategory.DEICTIC_FOLLOWUP
            and result_sets
            and result_sets[0].results
        ):
            rs = result_sets[0]
            q_res = self._qwen.resolve_semantic(
                user_text=user_text,
                candidates=rs.results,
                context_id=rs.originating_context_id,
                context_generation=rs.observation_generation,
            )
            if q_res.resolution_status == ContextResolutionStatus.RESOLVED:
                self._emit("CONTEXT_RESOLVED")
                return q_res
            if q_res.resolution_status == ContextResolutionStatus.FALLBACK_REQUIRED:
                self._emit("CONTEXT_MODEL_FALLBACK")
            return q_res

        if res.resolution_status in {
            ContextResolutionStatus.NO_CONTEXT,
            ContextResolutionStatus.CONTEXT_EXPIRED,
            ContextResolutionStatus.AMBIGUOUS,
            ContextResolutionStatus.OUT_OF_RANGE,
            ContextResolutionStatus.APPLICATION_CHANGED,
            ContextResolutionStatus.PAGE_CHANGED,
        }:
            self._emit("CONTEXT_CLARIFICATION_REQUIRED")
            clr = self._clarification.build_clarification(
                job_id=job_id,
                reason_code=res.resolution_status.value,
                context_generation=self._store.generation,
                original_request=user_text,
                detail=res.clarification_question,
                app_name=res.resolved_app_identity,
            )
            self._store.set_clarification(clr)

        return res

    def get_status(self) -> dict[str, Any]:
        stats = self._store.snapshot_stats()
        return {
            "enabled": self._config.agent.context.enabled,
            "ephemeral_only": self._config.agent.context.ephemeral_only,
            "ttl_seconds": self._config.agent.context.ttl_seconds,
            **stats,
        }
