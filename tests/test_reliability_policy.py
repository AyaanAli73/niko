"""Tests for reliability-based capability policies and runtime route restrictions."""

from __future__ import annotations

from jarvis_lite.brain.evaluation.models import (
    CaseEvaluationOutcome,
    ExpectedOutcomeClass,
    ReliabilityPolicyState,
)
from jarvis_lite.brain.evaluation.reliability_policy import (
    evaluate_reliability_policies,
    is_model_route_restricted,
)
from jarvis_lite.brain.planning import StructuredPlannerOrchestrator
from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def test_unreliable_domain_locale_is_disabled_without_disabling_rules() -> None:
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config

    # Simulate 4 Hinglish audio model cases with 25% accuracy (< 85% threshold)
    outcomes = [
        CaseEvaluationOutcome(
            case_id=f"h_{i}",
            split="holdout",
            locale="hinglish",
            domain="audio",
            mode="HYBRID",
            expected_outcome=ExpectedOutcomeClass.CORRECT_ACTION.value,
            actual_status="MATCHED",
            proposed_kind="answer" if i > 0 else "action",
            exact_plan_match=(i == 0),
            used_model=True,
        )
        for i in range(4)
    ]
    # Add 4 English application cases with 100% accuracy (>= 85%)
    outcomes.extend(
        CaseEvaluationOutcome(
            case_id=f"en_{i}",
            split="holdout",
            locale="en",
            domain="applications",
            mode="HYBRID",
            expected_outcome=ExpectedOutcomeClass.CORRECT_ACTION.value,
            actual_status="MATCHED",
            proposed_kind="action",
            exact_plan_match=True,
            used_model=True,
        )
        for i in range(4)
    )

    rel = evaluate_reliability_policies(
        config=cfg,
        hybrid_outcomes=outcomes,
        part_5_4_implemented=False,
    )
    by_key = {d["scope_key"]: d["policy_state"] for d in rel["decisions"]}
    assert by_key["audio:hinglish"] == ReliabilityPolicyState.DISABLED_UNRELIABLE.value
    assert by_key["applications:en"] == ReliabilityPolicyState.MODEL_CONFIRM_REQUIRED.value
    assert by_key["deterministic_router:*"] == ReliabilityPolicyState.ENABLED_RULES_ONLY.value
    assert by_key["context:multi_turn_references"] == ReliabilityPolicyState.VERIFICATION_PENDING.value


def test_configured_disabled_route_blocks_runtime_planner() -> None:
    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={
            "ai": {
                "enabled": True,
                "planner": {"enabled": True},
                "evaluation": {"disabled_model_routes": ["*:hinglish"]},
            }
        }
    ).config

    restricted, reason = is_model_route_restricted(cfg, domain="*", locale="hinglish")
    assert restricted is True
    assert reason

    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    orch = StructuredPlannerOrchestrator(tool_registry=treg, config=cfg)
    out = orch.plan_request(
        user_text="Awaaz thodi kam rakhna",
        request_id="req-pol-1",
        session_id="sess-pol-1",
        require_planner_enabled=True,
    )
    assert out["ok"] is False
    assert out["status"] == "DISABLED"
    assert out["tool_execution_performed"] is False
