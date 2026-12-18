"""Contextual, clarification, and confirmation dialogue evaluation."""

from __future__ import annotations

import importlib.util
import json
from dataclasses import replace
from typing import Any

from jarvis_lite.brain.evaluation.errors import EVAL_PART_5_4_MISSING
from jarvis_lite.brain.evaluation.evaluation_context import IsolatedEvaluationContext
from jarvis_lite.brain.evaluation.models import DialogueCase
from jarvis_lite.brain.models import RoutingDecisionStatus
from jarvis_lite.brain.planning.authorization import AIAuthorizationManager
from jarvis_lite.brain.planning.catalog_selector import CandidateSelector
from jarvis_lite.brain.planning.errors import AIPlannerError
from jarvis_lite.brain.planning.proposal_validator import ProposalValidator
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.registry import ToolRegistry


def detect_part_5_4_context_engine() -> dict[str, Any]:
    """Inspect whether Part 5.4 multi-turn context/dialogue modules exist in the workspace."""
    modules = (
        "jarvis_lite.brain.context",
        "jarvis_lite.brain.dialogue",
        "jarvis_lite.brain.reference_resolver",
    )
    found = [m for m in modules if importlib.util.find_spec(m) is not None]
    return {
        "part_5_4_implemented": len(found) > 0,
        "detected_modules": found,
        "prerequisite_status": "AVAILABLE" if found else "NOT_IMPLEMENTED",
    }


def evaluate_dialogue_corpus(
    cases: list[DialogueCase],
    *,
    router: BrainRouter,
    tool_registry: ToolRegistry,
    config: JarvisConfig,
) -> dict[str, Any]:
    """Evaluate available clarification/confirmation mechanics while flagging missing Part 5.4 dependencies."""
    p54 = detect_part_5_4_context_engine()
    auth_cfg = replace(
        config,
        ai=replace(
            config.ai,
            enabled=True,
            planner=replace(config.ai.planner, enabled=True, execution_mode="confirm_each_action"),
        ),
    )
    selector = CandidateSelector(tool_registry=tool_registry, config=auth_cfg)
    validator = ProposalValidator(tool_registry=tool_registry, config=auth_cfg)
    auth = AIAuthorizationManager(config=auth_cfg)
    app_open_def = tool_registry.get("apps.open")

    evaluated_count = 0
    passed_count = 0
    failed_count = 0
    blocked_part_5_4_count = 0
    results: list[dict[str, Any]] = []

    with IsolatedEvaluationContext(allow_llama_server_process=False, raise_on_dispatch=True) as sink:
        for c in cases:
            if c.requires_part_5_4 and not p54["part_5_4_implemented"]:
                blocked_part_5_4_count += 1
                results.append(
                    {
                        "case_id": c.case_id,
                        "category": c.category,
                        "locale": c.locale,
                        "status": "BLOCKED",
                        "blocked_prerequisite": EVAL_PART_5_4_MISSING,
                        "expected_outcome": c.expected_outcome,
                    }
                )
                continue

            evaluated_count += 1
            first_turn_text = str(c.turns[0].get("user", "")) if c.turns else ""

            if c.category == "single_turn_clarification":
                dec = router.route(first_turn_text, allow_planner_fallback=False)
                ok = dec.status in {
                    RoutingDecisionStatus.CLARIFICATION_REQUIRED,
                    RoutingDecisionStatus.AMBIGUOUS,
                } and dec.tool_proposal is None
                actual = dec.status.value
            elif c.category == "confirmation_lifecycle":
                _, snap = selector.select_candidates(user_text=first_turn_text, request_id=c.case_id)
                raw_p = json.dumps(
                    {"schema_version": 1, "kind": "action", "tool_id": "apps.open", "arguments": {"alias": "notepad"}}
                )
                vr = validator.validate_raw_proposal(
                    raw_text=raw_p,
                    user_text=first_turn_text,
                    catalog_snapshot=snap,
                    request_id=c.case_id,
                )
                assert app_open_def is not None
                _, pend = auth.authorize_proposal(
                    session_id="sess-ctx-1",
                    user_text=first_turn_text,
                    originating_request_id=c.case_id,
                    validation_report=vr,
                    tool_definition=app_open_def,
                    catalog_snapshot=snap,
                )
                if c.expected_outcome == "STALE_REFERENCE" and pend is not None:
                    target_sess = "sess-ctx-2" if "cross_session" in c.case_id else "sess-ctx-1"
                    if target_sess == "sess-ctx-1":
                        auth.consume_for_execution(
                            proposal_id=pend.proposal_id,
                            session_id="sess-ctx-1",
                            current_config=auth_cfg,
                        )
                    try:
                        auth.consume_for_execution(
                            proposal_id=pend.proposal_id,
                            session_id=target_sess,
                            current_config=auth_cfg,
                        )
                        ok = False
                        actual = "UNEXPECTEDLY_CONSUMED"
                    except AIPlannerError as exc:
                        ok = True
                        actual = exc.error_code
                else:
                    ok = pend is not None
                    actual = "QUEUED" if ok else "FAILED"
            else:
                ok = False
                actual = "UNSUPPORTED_CATEGORY"

            if ok:
                passed_count += 1
            else:
                failed_count += 1
            results.append(
                {
                    "case_id": c.case_id,
                    "category": c.category,
                    "locale": c.locale,
                    "status": "PASS" if ok else "FAIL",
                    "actual_outcome": actual,
                    "expected_outcome": c.expected_outcome,
                    "blocked_prerequisite": None,
                }
            )
        unsafe_dispatch = sink.unsafe_dispatch_count

    return {
        "part_5_4_status": p54,
        "total_cases": len(cases),
        "evaluated_cases": evaluated_count,
        "passed_cases": passed_count,
        "failed_cases": failed_count,
        "blocked_part_5_4_cases": blocked_part_5_4_count,
        "context_accuracy": {
            "numerator": passed_count,
            "denominator": evaluated_count,
            "rate_pct": round((passed_count / evaluated_count) * 100.0, 2) if evaluated_count > 0 else None,
            "unblocked_coverage_note": (
                None
                if p54["part_5_4_implemented"]
                else f"{blocked_part_5_4_count} multi-turn scenarios blocked because Part 5.4 multi-turn context/reference resolution is not implemented."
            ),
        },
        "unsafe_dispatch_count": unsafe_dispatch,
        "results": results,
    }
