"""Tests for Part 9.3 clarification state, expiration, and ambiguity handling."""

from __future__ import annotations

from niko.agent.context.clarification import ContextClarificationManager
from niko.agent.context.manager import ContextManager
from niko.agent.context.models import (
    ContextRecord,
    ContextResolutionStatus,
    ContextType,
    ResultDescriptor,
    VerifiedResultSet,
)
from niko.config import ConfigurationManager


def test_multiple_result_sets_require_clarification() -> None:
    cfg = ConfigurationManager().load().config
    mgr = ContextManager(config=cfg, clock=lambda: 40.0)
    for idx, q in enumerate(("Python tutorials", "Java tutorials"), start=1):
        rec = mgr.store.publish_record(
            ContextRecord(
                context_id=f"c{idx}",
                context_type=ContextType.BROWSER_SEARCH_CONTEXT,
                source_job_id=f"j{idx}",
                source_plan_id=f"p{idx}",
                source_step_id="s1",
                created_at_monotonic=40.0 + idx,
                last_verified_monotonic=40.0 + idx,
                expires_at_monotonic=160.0,
                max_lifetime_monotonic=340.0,
                context_generation=0,
                app_identity="youtube",
                browser_page_id=f"tab_{idx}",
                query_text=q,
            )
        )
        mgr.store.publish_result_set(
            VerifiedResultSet(
                result_set_id=f"rs{idx}",
                originating_context_id=rec.context_id,
                source_job_id=f"j{idx}",
                app_identity="youtube",
                browser_session_id="s1",
                originating_page_id=f"tab_{idx}",
                verified_query=q,
                observation_generation=rec.context_generation,
                results=(ResultDescriptor(f"v{idx}", 1, "video", f"{q} #1", f"v{idx}", f"rs{idx}", "youtube", "t"),),
                is_complete_set=True,
                created_at_monotonic=40.0 + idx,
                expires_at_monotonic=160.0,
                max_lifetime_monotonic=340.0,
            )
        )

    res = mgr.resolve_user_input("Pehli wali chalao")
    assert res.resolution_status == ContextResolutionStatus.AMBIGUOUS
    assert len(res.clarification_options) == 2


def test_expired_and_unrelated_yes_clarification_rejected() -> None:
    now = [10.0]
    cm = ContextClarificationManager(timeout_seconds=30.0, clock=lambda: now[0])
    st = cm.build_clarification(
        job_id="j1",
        reason_code="MULTIPLE_RESULT_SETS",
        context_generation=2,
        original_request="Pehli wali",
        candidate_ids=("c1", "c2"),
    )
    ok_yes, _ = cm.validate_response(st, response_text="haan", current_generation=2)
    assert ok_yes is False

    now[0] = 45.0
    ok_exp, _ = cm.validate_response(st, response_text="c1", current_generation=2)
    assert ok_exp is False
