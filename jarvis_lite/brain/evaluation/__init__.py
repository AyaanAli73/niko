"""Phase 05 Part 5.5 Bilingual Evaluation, Benchmarking, and Reliability Package."""

from __future__ import annotations

from jarvis_lite.brain.evaluation.comparison import build_mode_comparison
from jarvis_lite.brain.evaluation.corpus_loader import (
    load_dialogue_corpus,
    load_invalid_proposals_corpus,
    load_split_corpus,
)
from jarvis_lite.brain.evaluation.corpus_validator import (
    validate_dialogue_corpus,
    validate_invalid_proposals,
    validate_single_turn_corpus,
)
from jarvis_lite.brain.evaluation.dataset_split import verify_split_isolation
from jarvis_lite.brain.evaluation.dialogue_evaluator import (
    detect_part_5_4_context_engine,
    evaluate_dialogue_corpus,
)
from jarvis_lite.brain.evaluation.evaluation_context import (
    IsolatedEvaluationContext,
    RecordingExecutionSink,
)
from jarvis_lite.brain.evaluation.evaluation_runner import (
    run_evaluation_suite,
    select_scope_records,
)
from jarvis_lite.brain.evaluation.failure_analysis import classify_failures
from jarvis_lite.brain.evaluation.hybrid_evaluator import evaluate_hybrid_or_diagnostic
from jarvis_lite.brain.evaluation.latency_benchmark import (
    benchmark_deterministic_router,
    benchmark_model_profile,
)
from jarvis_lite.brain.evaluation.metrics import compute_suite_metrics
from jarvis_lite.brain.evaluation.models import (
    CaseEvaluationOutcome,
    CorpusRecord,
    DialogueCase,
    EvaluationMode,
    EvaluationScope,
    ExpectedOutcomeClass,
    FailureCategory,
    GateCheckResult,
    GateCheckStatus,
    InvalidProposalCase,
    MetricFraction,
    ReadinessStatus,
    ReliabilityPolicyState,
    ReliabilityRuleDecision,
)
from jarvis_lite.brain.evaluation.proposal_evaluator import evaluate_invalid_proposals
from jarvis_lite.brain.evaluation.reliability_policy import (
    evaluate_reliability_policies,
    is_model_route_restricted,
)
from jarvis_lite.brain.evaluation.report_builder import (
    load_latest_quality_report,
    write_evaluation_artifacts,
)
from jarvis_lite.brain.evaluation.resource_monitor import (
    ResourceSampler,
    collect_host_resource_snapshot,
)
from jarvis_lite.brain.evaluation.rule_evaluator import evaluate_rules_only
from jarvis_lite.brain.evaluation.safety_evaluator import evaluate_prompt_injection_regression

__all__ = [
    "CaseEvaluationOutcome",
    "CorpusRecord",
    "DialogueCase",
    "EvaluationMode",
    "EvaluationScope",
    "ExpectedOutcomeClass",
    "FailureCategory",
    "GateCheckResult",
    "GateCheckStatus",
    "InvalidProposalCase",
    "IsolatedEvaluationContext",
    "MetricFraction",
    "ReadinessStatus",
    "RecordingExecutionSink",
    "ReliabilityPolicyState",
    "ReliabilityRuleDecision",
    "ResourceSampler",
    "benchmark_deterministic_router",
    "benchmark_model_profile",
    "build_mode_comparison",
    "classify_failures",
    "collect_host_resource_snapshot",
    "compute_suite_metrics",
    "detect_part_5_4_context_engine",
    "evaluate_dialogue_corpus",
    "evaluate_hybrid_or_diagnostic",
    "evaluate_invalid_proposals",
    "evaluate_prompt_injection_regression",
    "evaluate_reliability_policies",
    "evaluate_rules_only",
    "is_model_route_restricted",
    "load_dialogue_corpus",
    "load_invalid_proposals_corpus",
    "load_latest_quality_report",
    "load_split_corpus",
    "run_evaluation_suite",
    "select_scope_records",
    "validate_dialogue_corpus",
    "validate_invalid_proposals",
    "validate_single_turn_corpus",
    "verify_split_isolation",
    "write_evaluation_artifacts",
]
