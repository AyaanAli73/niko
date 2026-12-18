"""Tests for Part 9.3 deterministic and optional Qwen context resolution."""

from __future__ import annotations

from dataclasses import replace

from niko.agent.context.manager import ContextManager
from niko.agent.context.models import (
    ContextRecord,
    ContextResolutionStatus,
    ContextType,
    ResultDescriptor,
    SelectionContext,
    VerifiedResultSet,
)
from niko.brain.local_model.models import InferenceResult
from niko.config import ConfigurationManager


def _seed_youtube(mgr: ContextManager, now: float = 100.0) -> None:
    rec = mgr.store.publish_record(
        ContextRecord(
            context_id="ctx_yt",
            context_type=ContextType.BROWSER_SEARCH_CONTEXT,
            source_job_id="j1",
            source_plan_id="p1",
            source_step_id="s1",
            created_at_monotonic=now,
            last_verified_monotonic=now,
            expires_at_monotonic=now + 120.0,
            max_lifetime_monotonic=now + 300.0,
            context_generation=0,
            app_identity="youtube",
            browser_session_id="sess1",
            browser_page_id="page1",
            query_text="Python decorators",
        )
    )
    mgr.store.publish_result_set(
        VerifiedResultSet(
            result_set_id="rs_yt",
            originating_context_id=rec.context_id,
            source_job_id="j1",
            app_identity="youtube",
            browser_session_id="sess1",
            originating_page_id="page1",
            verified_query="Python decorators",
            observation_generation=rec.context_generation,
            results=(
                ResultDescriptor("v1", 1, "video", "Python Basics for Beginners", "v1", "rs_yt", "youtube", "test"),
                ResultDescriptor("v2", 2, "video", "Advanced Python Decorators", "v2", "rs_yt", "youtube", "test"),
            ),
            is_complete_set=True,
            created_at_monotonic=now,
            expires_at_monotonic=now + 120.0,
            max_lifetime_monotonic=now + 300.0,
        )
    )


def test_deterministic_resolution_with_model_disabled() -> None:
    cfg = ConfigurationManager().load().config
    mgr = ContextManager(config=cfg, clock=lambda: 100.0)
    _seed_youtube(mgr)

    r1 = mgr.resolve_user_input("Doosri video chalao")
    assert r1.resolution_status == ContextResolutionStatus.RESOLVED
    assert r1.used_model is False
    assert r1.resolved_ordinal == 2
    assert r1.selected_candidate_id == "v2"

    r2 = mgr.resolve_user_input("Wahi Google par search karo")
    assert r2.resolution_status == ContextResolutionStatus.RESOLVED
    assert r2.used_model is False
    assert r2.grounded_instruction == 'Search Google for "Python decorators"'


def test_relative_next_and_previous_without_wraparound() -> None:
    cfg = ConfigurationManager().load().config
    mgr = ContextManager(config=cfg, clock=lambda: 100.0)
    _seed_youtube(mgr)

    # No current selection -> NO_CONTEXT clarification
    r_none = mgr.resolve_user_input("Agli wali chalao")
    assert r_none.resolution_status == ContextResolutionStatus.NO_CONTEXT

    mgr.store.publish_selection(
        SelectionContext("rs_yt", "v1", 1, "VERIFIED", "v1", 100.0, "page1", "sess1")
    )
    r_next = mgr.resolve_user_input("Next video")
    assert r_next.resolution_status == ContextResolutionStatus.RESOLVED
    assert r_next.resolved_ordinal == 2

    # At last item -> OUT_OF_RANGE, no wraparound
    mgr.store.publish_selection(
        SelectionContext("rs_yt", "v2", 2, "VERIFIED", "v2", 100.0, "page1", "sess1")
    )
    r_end = mgr.resolve_user_input("Next video")
    assert r_end.resolution_status == ContextResolutionStatus.OUT_OF_RANGE


def test_qwen_semantic_resolution_and_unknown_candidate_rejected() -> None:
    cfg = ConfigurationManager().load().config
    cfg_ai = replace(cfg, ai=replace(cfg.ai, enabled=True))

    class _FakeModel:
        def __init__(self, txt: str) -> None:
            self._txt = txt

        def generate(self, _req) -> InferenceResult:
            return InferenceResult("r", "qwen", "llama_cpp", "OK", generated_text=self._txt)

    mgr_ok = ContextManager(
        config=cfg_ai,
        model_service=_FakeModel('{"schema_version": 1, "type": "resolved", "candidate_id": "v1"}'),
        clock=lambda: 100.0,
    )
    _seed_youtube(mgr_ok)
    res_ok = mgr_ok.resolve_user_input("Woh beginner wali video kholo")
    assert res_ok.resolution_status == ContextResolutionStatus.RESOLVED
    assert res_ok.used_model is True
    assert res_ok.selected_candidate_id == "v1"

    mgr_bad = ContextManager(
        config=cfg_ai,
        model_service=_FakeModel('{"schema_version": 1, "type": "resolved", "candidate_id": "invented_id"}'),
        clock=lambda: 100.0,
    )
    _seed_youtube(mgr_bad)
    res_bad = mgr_bad.resolve_user_input("Woh beginner wali video kholo")
    assert res_bad.resolution_status == ContextResolutionStatus.AMBIGUOUS
