"""Tests for Part 9.3 browser page/session validation and closed-page protection."""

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


def test_closed_browser_page_blocks_follow_up() -> None:
    page_open = [True]
    cfg = ConfigurationManager().load().config
    mgr = ContextManager(
        config=cfg,
        browser_page_probe=lambda _sid, _pid: (page_open[0], "Page closed" if not page_open[0] else "ok"),
        clock=lambda: 20.0,
    )
    rec = mgr.store.publish_record(
        ContextRecord(
            context_id="c1",
            context_type=ContextType.BROWSER_SEARCH_CONTEXT,
            source_job_id="j1",
            source_plan_id="p1",
            source_step_id="s1",
            created_at_monotonic=20.0,
            last_verified_monotonic=20.0,
            expires_at_monotonic=140.0,
            max_lifetime_monotonic=320.0,
            context_generation=0,
            app_identity="youtube",
            browser_session_id="sess_1",
            browser_page_id="page_1",
            query_text="python",
        )
    )
    mgr.store.publish_result_set(
        VerifiedResultSet(
            result_set_id="rs1",
            originating_context_id=rec.context_id,
            source_job_id="j1",
            app_identity="youtube",
            browser_session_id="sess_1",
            originating_page_id="page_1",
            verified_query="python",
            observation_generation=rec.context_generation,
            results=(ResultDescriptor("v1", 1, "video", "Video 1", "v1", "rs1", "youtube", "test"),),
            is_complete_set=True,
            created_at_monotonic=20.0,
            expires_at_monotonic=140.0,
            max_lifetime_monotonic=320.0,
        )
    )

    assert mgr.resolve_user_input("Pehli wali chalao").resolution_status == ContextResolutionStatus.RESOLVED
    page_open[0] = False
    closed_res = mgr.resolve_user_input("Pehli wali chalao")
    assert closed_res.resolution_status == ContextResolutionStatus.PAGE_CHANGED
