"""Tests for Part 9.3 ShortTermContextStore bounds, eviction, generation, and clearing."""

from __future__ import annotations

from niko.agent.context.models import (
    ContextRecord,
    ContextStatus,
    ContextType,
    ResultDescriptor,
    VerifiedResultSet,
)
from niko.agent.context.store import ShortTermContextStore


def _make_record(cid: str, now: float, job_id: str = "j1") -> ContextRecord:
    return ContextRecord(
        context_id=cid,
        context_type=ContextType.APPLICATION_CONTEXT,
        source_job_id=job_id,
        source_plan_id="p1",
        source_step_id="s1",
        created_at_monotonic=now,
        last_verified_monotonic=now,
        expires_at_monotonic=now + 120.0,
        max_lifetime_monotonic=now + 300.0,
        context_generation=0,
        app_identity="notepad",
    )


def test_store_capacity_eviction_and_clear() -> None:
    now = [100.0]
    store = ShortTermContextStore(
        max_context_records=3,
        max_result_sets=2,
        max_results_per_set=3,
        clock=lambda: now[0],
    )
    for i in range(4):
        now[0] += 1.0
        store.publish_record(_make_record(f"c{i}", now[0], job_id=f"j{i}"))

    active = store.get_active_records()
    assert len(active) == 3
    assert all(r.context_id != "c0" for r in active)

    # Stale job generation rejected
    stale = store.publish_record(_make_record("c_stale", now[0], job_id="j3"), job_generation=0)
    assert stale.status == ContextStatus.INVALIDATED

    # Clear removes everything
    assert store.clear_all() >= 1
    assert store.get_active_records() == ()


def test_result_set_bounds_and_per_set_cap() -> None:
    now = 50.0
    store = ShortTermContextStore(max_result_sets=2, max_results_per_set=2, clock=lambda: now)
    for idx in range(3):
        rs = VerifiedResultSet(
            result_set_id=f"rs_{idx}",
            originating_context_id=f"c_{idx}",
            source_job_id=f"j_{idx}",
            app_identity="youtube",
            browser_session_id="s1",
            originating_page_id=f"p_{idx}",
            verified_query=f"query {idx}",
            observation_generation=0,
            results=tuple(
                ResultDescriptor(
                    result_id=f"r_{idx}_{j}",
                    ordinal=j,
                    result_type="video",
                    display_label=f"Video {j}",
                    safe_target_descriptor=f"r_{idx}_{j}",
                    result_set_id=f"rs_{idx}",
                    app_identity="youtube",
                    verification_provenance="test",
                )
                for j in range(1, 5)
            ),
            is_complete_set=True,
            created_at_monotonic=now + idx,
            expires_at_monotonic=now + 120.0,
            max_lifetime_monotonic=now + 300.0,
        )
        store.publish_result_set(rs)

    sets = store.get_active_result_sets()
    assert len(sets) == 2
    assert all(len(s.results) == 2 for s in sets)
