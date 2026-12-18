"""Tests for Part 9.3 context TTL expiration using controlled monotonic clock."""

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


def test_context_expires_after_ttl() -> None:
    now = [10.0]
    cfg = ConfigurationManager().load().config
    mgr = ContextManager(config=cfg, clock=lambda: now[0])
    rec = mgr.store.publish_record(
        ContextRecord(
            context_id="c1",
            context_type=ContextType.BROWSER_SEARCH_CONTEXT,
            source_job_id="j1",
            source_plan_id="p1",
            source_step_id="s1",
            created_at_monotonic=10.0,
            last_verified_monotonic=10.0,
            expires_at_monotonic=130.0,
            max_lifetime_monotonic=310.0,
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
            results=(ResultDescriptor("v1", 1, "video", "Video 1", "v1", "rs1", "youtube", "test"),),
            is_complete_set=True,
            created_at_monotonic=10.0,
            expires_at_monotonic=130.0,
            max_lifetime_monotonic=310.0,
        )
    )

    assert mgr.resolve_user_input("Pehli wali chalao").resolution_status == ContextResolutionStatus.RESOLVED
    now[0] = 135.0
    expired = mgr.resolve_user_input("Pehli wali chalao")
    assert expired.resolution_status in {ContextResolutionStatus.NO_CONTEXT, ContextResolutionStatus.CONTEXT_EXPIRED}
