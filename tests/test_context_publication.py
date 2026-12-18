"""Tests for Part 9.3 ContextPublisher verification and cancellation rules."""

from __future__ import annotations

from niko.agent.context.publisher import ContextPublisher
from niko.agent.context.store import ShortTermContextStore
from niko.agent.plan_schema import (
    PlanStep,
    PlanStepStatus,
    StepExecutionResult,
    ValidatedPlan,
    WorkflowExecutionResult,
    WorkflowStatus,
)


def _plan_search_and_play() -> ValidatedPlan:
    return ValidatedPlan(
        plan_id="p1",
        job_id="j1",
        goal="Search and play",
        steps=(
            PlanStep(step_id="s1", tool_id="browser.search_youtube", arguments={"query": "Python tutorials"}),
            PlanStep(step_id="s2", tool_id="browser.play_result", arguments={"index": 1}, depends_on=("s1",)),
        ),
        plan_digest="abc",
        planner_source="deterministic",
        used_model=False,
        requires_confirmation=False,
        confirmation_summary="",
        created_at_monotonic=10.0,
    )


def test_cancelled_workflow_publishes_nothing() -> None:
    store = ShortTermContextStore(clock=lambda: 10.0)
    pub = ContextPublisher(store=store, clock=lambda: 10.0)
    res = WorkflowExecutionResult(
        plan_id="p1",
        job_id="j1",
        status=WorkflowStatus.CANCELLED,
        completed_steps=1,
        total_steps=2,
        step_results=(
            StepExecutionResult(
                step_id="s1",
                tool_id="browser.search_youtube",
                status=PlanStepStatus.VERIFIED,
                outcome="VERIFIED",
                attempts=1,
                elapsed_ms=1.0,
                verified=True,
                side_effect_possible=False,
            ),
        ),
        elapsed_ms=1.0,
        cancelled=True,
    )
    assert pub.publish_from_workflow(plan=_plan_search_and_play(), result=res) == []
    assert store.get_active_result_sets() == ()


def test_partial_success_publishes_verified_search_not_failed_playback() -> None:
    store = ShortTermContextStore(clock=lambda: 10.0)
    pub = ContextPublisher(store=store, clock=lambda: 10.0)
    res = WorkflowExecutionResult(
        plan_id="p1",
        job_id="j1",
        status=WorkflowStatus.PARTIAL_SUCCESS,
        completed_steps=1,
        total_steps=2,
        step_results=(
            StepExecutionResult(
                step_id="s1",
                tool_id="browser.search_youtube",
                status=PlanStepStatus.VERIFIED,
                outcome="VERIFIED",
                attempts=1,
                elapsed_ms=1.0,
                verified=True,
                side_effect_possible=False,
                output_fields={"page_id": "yt_1"},
            ),
            StepExecutionResult(
                step_id="s2",
                tool_id="browser.play_result",
                status=PlanStepStatus.FAILED,
                outcome="FAILED",
                attempts=1,
                elapsed_ms=1.0,
                verified=False,
                side_effect_possible=False,
            ),
        ),
        elapsed_ms=2.0,
    )
    published = pub.publish_from_workflow(
        plan=_plan_search_and_play(),
        result=res,
        observed_items_by_step={"s1": [{"title": "Python 101"}]},
    )
    assert len(published) == 1
    assert len(store.get_active_result_sets()) == 1
    assert store.get_latest_selection() is None
