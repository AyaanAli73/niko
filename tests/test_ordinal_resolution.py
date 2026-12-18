"""Tests for Part 9.3 ordinal resolution, incomplete sets, and bounds."""

from __future__ import annotations

from niko.agent.context.manager import ContextManager
from niko.agent.context.models import (
    ContextRecord,
    ContextResolutionStatus,
    ContextType,
    ResultDescriptor,
    VerifiedResultSet,
)
from niko.config import ConfigurationManager


def test_ordinal_bounds_and_incomplete_last_guard() -> None:
    cfg = ConfigurationManager().load().config
    mgr = ContextManager(config=cfg, clock=lambda: 50.0)
    rec = mgr.store.publish_record(
        ContextRecord(
            context_id="c1",
            context_type=ContextType.BROWSER_SEARCH_CONTEXT,
            source_job_id="j1",
            source_plan_id="p1",
            source_step_id="s1",
            created_at_monotonic=50.0,
            last_verified_monotonic=50.0,
            expires_at_monotonic=170.0,
            max_lifetime_monotonic=350.0,
            context_generation=0,
            app_identity="youtube",
            browser_page_id="p1",
            query_text="python",
        )
    )
    mgr.store.publish_result_set(
        VerifiedResultSet(
            result_set_id="rs1",
            originating_context_id=rec.context_id,
            source_job_id="j1",
            app_identity="youtube",
            browser_session_id="s1",
            originating_page_id="p1",
            verified_query="python",
            observation_generation=rec.context_generation,
            results=(
                ResultDescriptor("id_a", 1, "video", "Video A", "id_a", "rs1", "youtube", "test"),
                ResultDescriptor("id_b", 2, "video", "Video B", "id_b", "rs1", "youtube", "test"),
            ),
            is_complete_set=False,
            created_at_monotonic=50.0,
            expires_at_monotonic=170.0,
            max_lifetime_monotonic=350.0,
        )
    )

    assert mgr.resolve_user_input("Result number 0").resolution_status == ContextResolutionStatus.OUT_OF_RANGE
    assert mgr.resolve_user_input("Result number 4").resolution_status == ContextResolutionStatus.OUT_OF_RANGE
    assert mgr.resolve_user_input("Last video chalao").resolution_status == ContextResolutionStatus.AMBIGUOUS
    r2 = mgr.resolve_user_input("Doosri video chalao")
    assert r2.resolution_status == ContextResolutionStatus.RESOLVED
    assert r2.selected_candidate_id == "id_b"
