"""Trusted cross-job context publication boundary (Phase 09 Part 9.3)."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from typing import Any

from niko.agent.context.models import (
    ContextRecord,
    ContextType,
    ResultDescriptor,
    SelectionContext,
    VerifiedResultSet,
    is_sensitive_text,
    sanitize_label,
)
from niko.agent.context.store import ShortTermContextStore
from niko.agent.plan_schema import (
    PlanStepStatus,
    ValidatedPlan,
    WorkflowExecutionResult,
)


class ContextPublisher:
    """Publishes immutable contextual descriptors ONLY from verified execution evidence."""

    def __init__(
        self,
        *,
        store: ShortTermContextStore,
        ttl_seconds: float = 120.0,
        max_lifetime_seconds: float = 300.0,
        max_label_chars: int = 160,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._store = store
        self._ttl = max(5.0, float(ttl_seconds))
        self._max_lt = max(self._ttl, float(max_lifetime_seconds))
        self._max_label_chars = max(20, int(max_label_chars))
        self._clock = clock

    def publish_from_workflow(
        self,
        *,
        plan: ValidatedPlan,
        result: WorkflowExecutionResult,
        job_generation: int = 1,
        observed_items_by_step: dict[str, list[dict[str, Any]]] | None = None,
    ) -> list[str]:
        """Extract & publish eligible verified outputs; never publish cancelled or unverified steps."""
        if result.cancelled:
            return []

        published_ids: list[str] = []
        now = self._clock()
        step_map = {s.step_id: s for s in plan.steps}
        items_map = observed_items_by_step or {}

        for step_res in result.step_results:
            if not step_res.verified or step_res.status != PlanStepStatus.VERIFIED:
                continue
            step = step_map.get(step_res.step_id)
            if step is None:
                continue

            if step_res.tool_id in {"browser.search_youtube", "browser.search_google"}:
                query = str(step.arguments.get("query", "")).strip()
                if not query or is_sensitive_text(query):
                    continue
                service = "youtube" if step_res.tool_id == "browser.search_youtube" else "google"
                ctx_id = f"ctx_{uuid.uuid4().hex[:10]}"
                rs_id = f"rs_{uuid.uuid4().hex[:10]}"
                page_id = str(step_res.output_fields.get("page_id") or step_res.output_fields.get("current_url") or "page_1")
                session_id = str(step_res.output_fields.get("browser_session_id") or "managed_browser")

                raw_items = items_map.get(step_res.step_id, [])
                descriptors: list[ResultDescriptor] = []
                for idx, item in enumerate(raw_items, start=1):
                    label = sanitize_label(str(item.get("title") or item.get("label") or f"Result {idx}"), max_chars=self._max_label_chars)
                    rid = str(item.get("result_id") or f"{rs_id}_r{idx}")
                    descriptors.append(
                        ResultDescriptor(
                            result_id=rid,
                            ordinal=int(item.get("ordinal", idx)),
                            result_type=str(item.get("result_type") or ("video" if service == "youtube" else "result")),
                            display_label=label,
                            safe_target_descriptor=str(item.get("target_id") or rid),
                            result_set_id=rs_id,
                            app_identity=service,
                            verification_provenance=f"job:{result.job_id}/step:{step_res.step_id}",
                            eligible=bool(item.get("eligible", True)),
                        )
                    )

                rec = self._store.publish_record(
                    ContextRecord(
                        context_id=ctx_id,
                        context_type=ContextType.BROWSER_SEARCH_CONTEXT,
                        source_job_id=result.job_id,
                        source_plan_id=result.plan_id,
                        source_step_id=step_res.step_id,
                        created_at_monotonic=now,
                        last_verified_monotonic=now,
                        expires_at_monotonic=now + self._ttl,
                        max_lifetime_monotonic=now + self._max_lt,
                        context_generation=0,
                        app_identity=service,
                        browser_session_id=session_id,
                        browser_page_id=page_id,
                        query_text=query,
                        verification_provenance=step_res.outcome,
                    ),
                    job_generation=job_generation,
                )
                self._store.publish_result_set(
                    VerifiedResultSet(
                        result_set_id=rs_id,
                        originating_context_id=rec.context_id,
                        source_job_id=result.job_id,
                        app_identity=service,
                        browser_session_id=session_id,
                        originating_page_id=page_id,
                        verified_query=query,
                        observation_generation=rec.context_generation,
                        results=tuple(descriptors),
                        is_complete_set=bool(descriptors),
                        created_at_monotonic=now,
                        expires_at_monotonic=now + self._ttl,
                        max_lifetime_monotonic=now + self._max_lt,
                    ),
                    job_generation=job_generation,
                )
                published_ids.append(rec.context_id)

            elif step_res.tool_id in {"browser.play_result", "browser.open_video_result"}:
                ordinal = int(step.arguments.get("index", 1))
                active_sets = self._store.get_active_result_sets()
                if active_sets:
                    rs = active_sets[0]
                    target = next((r for r in rs.results if r.ordinal == ordinal), None)
                    sel_id = target.result_id if target else f"{rs.result_set_id}_r{ordinal}"
                    self._store.publish_selection(
                        SelectionContext(
                            result_set_id=rs.result_set_id,
                            selected_result_id=sel_id,
                            ordinal=ordinal,
                            verification_status=step_res.outcome,
                            current_target_id=sel_id,
                            selected_at_monotonic=now,
                            lineage_page_id=rs.originating_page_id,
                            browser_session_id=rs.browser_session_id,
                        )
                    )
                    published_ids.append(sel_id)

            elif step_res.tool_id == "apps.open":
                alias = str(step.arguments.get("alias", "")).strip()
                if alias and not is_sensitive_text(alias):
                    ctx_id = f"ctx_{uuid.uuid4().hex[:10]}"
                    rec = self._store.publish_record(
                        ContextRecord(
                            context_id=ctx_id,
                            context_type=ContextType.APPLICATION_CONTEXT,
                            source_job_id=result.job_id,
                            source_plan_id=result.plan_id,
                            source_step_id=step_res.step_id,
                            created_at_monotonic=now,
                            last_verified_monotonic=now,
                            expires_at_monotonic=now + self._ttl,
                            max_lifetime_monotonic=now + self._max_lt,
                            context_generation=0,
                            app_identity=alias,
                            window_id=str(step_res.output_fields.get("window_handle") or ""),
                            window_title=sanitize_label(
                                str(step_res.output_fields.get("window_title") or alias),
                                max_chars=self._max_label_chars,
                            ),
                            verification_provenance=step_res.outcome,
                        ),
                        job_generation=job_generation,
                    )
                    published_ids.append(rec.context_id)

        return published_ids
