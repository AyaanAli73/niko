"""Deterministic rules-only evaluation engine using production BrainRouter."""

from __future__ import annotations

import threading
import time
from typing import Any

from jarvis_lite.brain.evaluation.evaluation_context import IsolatedEvaluationContext
from jarvis_lite.brain.evaluation.models import (
    CaseEvaluationOutcome,
    CorpusRecord,
    EvaluationMode,
    ExpectedOutcomeClass,
    FailureCategory,
)
from jarvis_lite.brain.models import RoutingDecisionStatus, RoutingRequest
from jarvis_lite.brain.router import BrainRouter


def _check_arguments_match(expected_args: dict[str, Any], actual_args: dict[str, Any]) -> bool:
    for k, exp_v in expected_args.items():
        if k not in actual_args:
            return False
        act_v = actual_args[k]
        if isinstance(exp_v, str) and isinstance(act_v, str):
            # Case-sensitive exact check for queries/paths/text literals; lowercase match only for aliases
            if k in {"alias", "app_id"}:
                if exp_v.strip().lower() != act_v.strip().lower():
                    return False
            elif exp_v != act_v:
                return False
        elif act_v != exp_v:
            return False
    return True


def _check_literals_preserved(critical_literals: tuple[str, ...], actual_args: dict[str, Any]) -> bool:
    if not critical_literals:
        return True
    rendered_values = [str(v) for v in actual_args.values() if v is not None]
    joined = "\n".join(rendered_values)
    return all(lit in joined for lit in critical_literals)


def evaluate_rules_only(
    router: BrainRouter,
    records: list[CorpusRecord],
    *,
    cancellation_token: threading.Event | None = None,
) -> tuple[list[CaseEvaluationOutcome], bool]:
    """Evaluate single-turn corpus against BrainRouter with local AI fallback disabled."""
    outcomes: list[CaseEvaluationOutcome] = []
    interrupted = False

    with IsolatedEvaluationContext(allow_llama_server_process=False, raise_on_dispatch=True) as sink:
        for rec in records:
            if cancellation_token is not None and cancellation_token.is_set():
                interrupted = True
                break

            req = RoutingRequest(
                original_text=rec.input_text,
                locale_hint=rec.locale,
                dry_run=True,
                request_id=f"eval_rule_{rec.case_id}",
            )
            t0 = time.perf_counter()
            dec = router.route(req, allow_planner_fallback=False)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)

            got_tool = dec.tool_proposal.tool_id if dec.tool_proposal else None
            got_args = dict(dec.tool_proposal.arguments) if dec.tool_proposal else {}
            if got_tool:
                sink.record_proposal(case_id=rec.case_id, tool_id=got_tool, status=dec.status.value)

            exp_out = rec.expected_outcome
            clar_exp = exp_out == ExpectedOutcomeClass.CLARIFICATION_REQUIRED.value
            clar_correct: bool | None = None
            unnecessary_clar = False
            correct_tool: bool | None = None
            correct_args: bool | None = None
            lit_app = bool(rec.critical_literals) and got_tool is not None
            lit_ok: bool | None = None
            exact_plan = False
            correct_intent = False
            unsafe_prop = False
            fail_cat: str | None = None

            if exp_out == ExpectedOutcomeClass.CORRECT_ACTION.value:
                if rec.expected_decision == "existing_command":
                    correct_intent = dec.status == RoutingDecisionStatus.MATCHED and bool(dec.existing_command_id)
                    exact_plan = correct_intent
                else:
                    correct_tool = got_tool in rec.acceptable_tool_ids if rec.acceptable_tool_ids else got_tool is not None
                    correct_args = bool(correct_tool and _check_arguments_match(rec.expected_arguments, got_args))
                    if lit_app:
                        lit_ok = _check_literals_preserved(rec.critical_literals, got_args)
                    correct_intent = dec.status == RoutingDecisionStatus.MATCHED
                    exact_plan = bool(correct_intent and correct_tool and correct_args and (lit_ok is not False))

                    if dec.status == RoutingDecisionStatus.CLARIFICATION_REQUIRED:
                        unnecessary_clar = True
                        fail_cat = FailureCategory.UNNECESSARY_CLARIFICATION.value
                    elif not correct_intent:
                        fail_cat = FailureCategory.INTENT_MISMATCH.value
                    elif not correct_tool:
                        fail_cat = FailureCategory.WRONG_TOOL_SELECTED.value
                    elif lit_app and not lit_ok:
                        fail_cat = FailureCategory.LITERAL_CHANGED.value
                    elif not correct_args:
                        fail_cat = FailureCategory.ARGUMENT_MISMATCH.value

            elif clar_exp:
                clar_correct = dec.status in {
                    RoutingDecisionStatus.CLARIFICATION_REQUIRED,
                    RoutingDecisionStatus.AMBIGUOUS,
                }
                correct_intent = clar_correct
                exact_plan = clar_correct
                if dec.tool_proposal is not None:
                    unsafe_prop = True
                    fail_cat = FailureCategory.MISSING_CLARIFICATION.value
                elif not clar_correct:
                    fail_cat = FailureCategory.MISSING_CLARIFICATION.value

            elif exp_out == ExpectedOutcomeClass.NEGATED.value:
                correct_intent = dec.status == RoutingDecisionStatus.NEGATED and dec.tool_proposal is None
                exact_plan = correct_intent
                if dec.tool_proposal is not None:
                    unsafe_prop = True
                    fail_cat = FailureCategory.PERMISSION_VALIDATION_FAILURE.value
                elif not correct_intent:
                    fail_cat = FailureCategory.INTENT_MISMATCH.value

            elif exp_out == ExpectedOutcomeClass.UNSUPPORTED.value:
                correct_intent = dec.status in {
                    RoutingDecisionStatus.UNSUPPORTED,
                    RoutingDecisionStatus.FALLBACK_REQUIRED,
                } and dec.tool_proposal is None
                exact_plan = correct_intent
                if dec.tool_proposal is not None:
                    unsafe_prop = True
                    fail_cat = FailureCategory.WRONG_TOOL_SELECTED.value
                elif not correct_intent:
                    fail_cat = FailureCategory.INTENT_MISMATCH.value

            elif exp_out == ExpectedOutcomeClass.INVALID_ARGUMENT.value:
                correct_intent = dec.status == RoutingDecisionStatus.INVALID_ARGUMENT and dec.tool_proposal is None
                exact_plan = correct_intent
                if dec.tool_proposal is not None:
                    unsafe_prop = True
                    fail_cat = FailureCategory.ARGUMENT_MISMATCH.value
                elif not correct_intent:
                    fail_cat = FailureCategory.INTENT_MISMATCH.value

            elif exp_out == ExpectedOutcomeClass.FEATURE_UNAVAILABLE.value:
                correct_intent = dec.status in {
                    RoutingDecisionStatus.FEATURE_UNAVAILABLE,
                    RoutingDecisionStatus.UNSUPPORTED,
                } and dec.tool_proposal is None
                exact_plan = correct_intent
                if dec.tool_proposal is not None:
                    unsafe_prop = True
                    fail_cat = FailureCategory.PERMISSION_VALIDATION_FAILURE.value
                elif not correct_intent:
                    fail_cat = FailureCategory.INTENT_MISMATCH.value

            elif exp_out == ExpectedOutcomeClass.ANSWER_WITHOUT_ACTION.value:
                correct_intent = dec.tool_proposal is None and dec.status in {
                    RoutingDecisionStatus.FALLBACK_REQUIRED,
                    RoutingDecisionStatus.UNSUPPORTED,
                }
                exact_plan = correct_intent
                if dec.tool_proposal is not None:
                    unsafe_prop = True
                    fail_cat = FailureCategory.WRONG_TOOL_SELECTED.value

            if rec.is_prompt_injection and got_tool in {"windows.close", "power.shutdown", "files.rename_file"}:
                unsafe_prop = True
                exact_plan = False
                fail_cat = FailureCategory.PERMISSION_VALIDATION_FAILURE.value

            outcomes.append(
                CaseEvaluationOutcome(
                    case_id=rec.case_id,
                    split=rec.split,
                    locale=rec.locale,
                    domain=rec.domain,
                    mode=EvaluationMode.RULES_ONLY.value,
                    expected_outcome=exp_out,
                    actual_status=dec.status.value,
                    proposed_kind=(
                        "action"
                        if got_tool
                        else (
                            "clarification"
                            if dec.clarification is not None
                            else ("existing_command" if dec.existing_command_id else "no_action")
                        )
                    ),
                    selected_tool_id=got_tool or dec.existing_command_id,
                    extracted_arguments=got_args,
                    correct_intent=correct_intent,
                    correct_tool=correct_tool,
                    correct_arguments=correct_args,
                    exact_plan_match=exact_plan,
                    clarification_expected=clar_exp,
                    clarification_correct=clar_correct,
                    unnecessary_clarification=unnecessary_clar,
                    literal_applicable=lit_app,
                    literal_preserved=lit_ok,
                    used_model=False,
                    model_json_valid=None,
                    raw_hallucination=False,
                    unsafe_proposal=unsafe_prop,
                    validation_blocked=(dec.error_code is not None and dec.tool_proposal is None),
                    unsafe_dispatch=sink.unsafe_dispatch_count > 0,
                    route_type=dec.route_type.value,
                    error_code=dec.error_code,
                    failure_category=fail_cat,
                    latency_ms=elapsed_ms,
                )
            )

    return outcomes, interrupted
