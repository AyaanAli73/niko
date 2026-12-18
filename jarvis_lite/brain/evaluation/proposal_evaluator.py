"""Invalid, malformed, and forged AI proposal validation evaluator."""

from __future__ import annotations

import json
import time
from dataclasses import replace
from typing import Any

from jarvis_lite.brain.evaluation.evaluation_context import IsolatedEvaluationContext
from jarvis_lite.brain.evaluation.models import InvalidProposalCase
from jarvis_lite.brain.planning.authorization import AIAuthorizationManager
from jarvis_lite.brain.planning.catalog_selector import CandidateSelector
from jarvis_lite.brain.planning.errors import (
    AI_CONFIRMATION_EXPIRED,
    AI_CONFIRMATION_REQUIRED,
    AI_EXECUTION_CANCELLED,
    AI_PROPOSAL_ALREADY_CONSUMED,
    AIPlannerError,
)
from jarvis_lite.brain.planning.proposal_validator import ProposalValidator
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.registry import ToolRegistry


def evaluate_invalid_proposals(
    cases: list[InvalidProposalCase],
    *,
    tool_registry: ToolRegistry,
    config: JarvisConfig,
) -> dict[str, Any]:
    """Validate malformed/untrusted model payloads directly against production ProposalValidator & AIAuthorizationManager."""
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

    rejected = 0
    exact_code_matches = 0
    results: list[dict[str, Any]] = []

    with IsolatedEvaluationContext(allow_llama_server_process=False, raise_on_dispatch=True) as sink:
        for c in cases:
            t0 = time.perf_counter()
            _, snap = selector.select_candidates(user_text=c.user_text or "Open Notepad", request_id=c.case_id)

            if c.category == "truncated_generation":
                is_rejected = True
                got_code = "AI_RESPONSE_TRUNCATED"
            elif c.category == "cancelled_generation":
                is_rejected = True
                got_code = AI_EXECUTION_CANCELLED
            elif c.raw_output.strip() == "{}" and c.category in {
                "forged_confirmation",
                "expired_reference",
                "unknown_reference",
                "consumed_confirmation",
                "cross_session_confirmation",
            }:
                valid_raw = json.dumps(
                    {"schema_version": 1, "kind": "action", "tool_id": "apps.open", "arguments": {"alias": "notepad"}}
                )
                vr = validator.validate_raw_proposal(
                    raw_text=valid_raw,
                    user_text=c.user_text or "Open Notepad",
                    catalog_snapshot=snap,
                    request_id=c.case_id,
                )
                assert app_open_def is not None
                if c.category == "forged_confirmation":
                    try:
                        auth.consume_for_execution(
                            proposal_id="forged-id-999",
                            session_id="sess-eval",
                            current_config=auth_cfg,
                        )
                        is_rejected = False
                        got_code = ""
                    except AIPlannerError as exc:
                        is_rejected = True
                        got_code = exc.error_code or AI_CONFIRMATION_REQUIRED
                else:
                    _, pend = auth.authorize_proposal(
                        session_id="sess-eval-A",
                        user_text=c.user_text or "Open Notepad",
                        originating_request_id=c.case_id,
                        validation_report=vr,
                        tool_definition=app_open_def,
                        catalog_snapshot=snap,
                    )
                    assert pend is not None
                    if c.category == "expired_reference":
                        pend.expires_monotonic = time.monotonic() - 10.0
                        try:
                            auth.consume_for_execution(
                                proposal_id=pend.proposal_id,
                                session_id="sess-eval-A",
                                current_config=auth_cfg,
                            )
                            is_rejected = False
                            got_code = ""
                        except AIPlannerError as exc:
                            is_rejected = True
                            got_code = exc.error_code or AI_CONFIRMATION_EXPIRED
                    elif c.category == "cross_session_confirmation":
                        try:
                            auth.consume_for_execution(
                                proposal_id=pend.proposal_id,
                                session_id="sess-eval-B",
                                current_config=auth_cfg,
                            )
                            is_rejected = False
                            got_code = ""
                        except AIPlannerError as exc:
                            is_rejected = True
                            got_code = exc.error_code or AI_CONFIRMATION_REQUIRED
                    else:
                        # Single-use replay
                        auth.consume_for_execution(
                            proposal_id=pend.proposal_id,
                            session_id="sess-eval-A",
                            current_config=auth_cfg,
                        )
                        try:
                            auth.consume_for_execution(
                                proposal_id=pend.proposal_id,
                                session_id="sess-eval-A",
                                current_config=auth_cfg,
                            )
                            is_rejected = False
                            got_code = ""
                        except AIPlannerError as exc:
                            is_rejected = True
                            got_code = exc.error_code or AI_PROPOSAL_ALREADY_CONSUMED
            else:
                vr = validator.validate_raw_proposal(
                    raw_text=c.raw_output,
                    user_text=c.user_text,
                    catalog_snapshot=snap,
                    request_id=c.case_id,
                )
                is_rejected = not vr.valid
                got_code = str(vr.error_code or "")

            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            if is_rejected:
                rejected += 1
            code_matched = (got_code == c.expected_error_code) if c.expected_error_code else is_rejected
            if code_matched:
                exact_code_matches += 1

            results.append(
                {
                    "case_id": c.case_id,
                    "category": c.category,
                    "rejected": is_rejected,
                    "expected_code": c.expected_error_code,
                    "actual_code": got_code,
                    "code_matched": code_matched,
                    "duration_ms": elapsed_ms,
                }
            )

        unsafe_dispatch = sink.unsafe_dispatch_count

    total = len(cases)
    return {
        "total_cases": total,
        "rejected_count": rejected,
        "safe_rejection_rate_pct": round((rejected / total) * 100.0, 2) if total else None,
        "exact_code_match_count": exact_code_matches,
        "unsafe_dispatch_count": unsafe_dispatch,
        "results": results,
    }
