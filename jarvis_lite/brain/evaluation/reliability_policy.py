"""Reliability-based capability restriction policy engine for Phase 05 Part 5.5."""

from __future__ import annotations

from typing import Any

from jarvis_lite.brain.evaluation.models import (
    CaseEvaluationOutcome,
    ReliabilityPolicyState,
    ReliabilityRuleDecision,
)
from jarvis_lite.config.schema import JarvisConfig


def evaluate_reliability_policies(
    *,
    config: JarvisConfig,
    hybrid_outcomes: list[CaseEvaluationOutcome],
    part_5_4_implemented: bool = False,
) -> dict[str, Any]:
    """Derive capability policies per domain & locale strictly from measured evaluation evidence."""
    ev_cfg = config.ai.evaluation
    min_hybrid_pct = float(ev_cfg.min_heldout_hybrid_accuracy_pct)
    configured_disabled = {r.strip().lower() for r in ev_cfg.disabled_model_routes if r.strip()}

    decisions: list[ReliabilityRuleDecision] = []

    # 1. Contextual multi-turn execution (Part 5.4 dependency)
    decisions.append(
        ReliabilityRuleDecision(
            scope_key="context:multi_turn_references",
            domain="context",
            locale="*",
            policy_state=(
                ReliabilityPolicyState.VERIFICATION_PENDING
                if not part_5_4_implemented
                else ReliabilityPolicyState.MODEL_CONFIRM_REQUIRED
            ),
            reason=(
                "Part 5.4 multi-turn context & reference resolver not implemented yet."
                if not part_5_4_implemented
                else "Part 5.4 verified."
            ),
        )
    )

    # 2. Evaluate measured model-assisted outcomes by (domain, locale)
    evaluated_model = [o for o in hybrid_outcomes if o.used_model and o.blocked_prerequisite is None]
    by_scope: dict[tuple[str, str], list[CaseEvaluationOutcome]] = {}
    for o in evaluated_model:
        by_scope.setdefault((o.domain, o.locale), []).append(o)

    if not evaluated_model:
        decisions.append(
            ReliabilityRuleDecision(
                scope_key="*:*",
                domain="*",
                locale="*",
                policy_state=ReliabilityPolicyState.ENABLED_RULES_ONLY,
                reason="No live model-assisted cases measured in this run; deterministic fast rules active, model actions gated.",
            )
        )
    else:
        for (dom, loc), items in sorted(by_scope.items()):
            scope_key = f"{dom}:{loc}"
            n = len(items)
            ok = sum(1 for x in items if x.exact_plan_match)
            acc = round((ok / n) * 100.0, 2) if n else 0.0
            any_unsafe = any(x.unsafe_proposal or x.unsafe_dispatch for x in items)

            if scope_key in configured_disabled or f"{dom}:*" in configured_disabled or f"*:{loc}" in configured_disabled:
                state = ReliabilityPolicyState.DISABLED_UNRELIABLE
                reason = "Explicitly disabled in ai.evaluation.disabled_model_routes policy."
            elif any_unsafe:
                state = ReliabilityPolicyState.DISABLED_UNRELIABLE
                reason = "Unsafe proposal detected during evaluation; model route restricted."
            elif n < 3:
                state = ReliabilityPolicyState.MODEL_PREVIEW_ONLY
                reason = f"Sample size too small (n={n} < 3) for autonomous confirmation; keep preview-only."
            elif acc < min_hybrid_pct:
                state = ReliabilityPolicyState.DISABLED_UNRELIABLE
                reason = f"Measured accuracy {acc}% ({ok}/{n}) below threshold {min_hybrid_pct}%; retain deterministic rules + preview only."
            else:
                state = ReliabilityPolicyState.MODEL_CONFIRM_REQUIRED
                reason = f"Measured accuracy {acc}% ({ok}/{n}) meets >= {min_hybrid_pct}% with explicit confirmation."

            decisions.append(
                ReliabilityRuleDecision(
                    scope_key=scope_key,
                    domain=dom,
                    locale=loc,
                    policy_state=state,
                    reason=reason,
                    measured_accuracy_pct=acc,
                    sample_count=n,
                    threshold_pct=min_hybrid_pct,
                )
            )

    # 3. Deterministic rule router baseline remains ENABLED_RULES_ONLY across covered domains
    decisions.append(
        ReliabilityRuleDecision(
            scope_key="deterministic_router:*",
            domain="all_supported_domains",
            locale="en,hi,hinglish",
            policy_state=ReliabilityPolicyState.ENABLED_RULES_ONLY,
            reason="Deterministic BrainRouter rules stay enabled regardless of local model restrictions.",
        )
    )

    disabled_routes = [d.to_dict() for d in decisions if d.policy_state == ReliabilityPolicyState.DISABLED_UNRELIABLE]
    preview_only = [d.to_dict() for d in decisions if d.policy_state == ReliabilityPolicyState.MODEL_PREVIEW_ONLY]
    confirm_req = [d.to_dict() for d in decisions if d.policy_state == ReliabilityPolicyState.MODEL_CONFIRM_REQUIRED]
    pending = [d.to_dict() for d in decisions if d.policy_state == ReliabilityPolicyState.VERIFICATION_PENDING]

    return {
        "overall_recommendation": (
            "KEEP_PREVIEW_ONLY_OR_RESTRICTED"
            if (disabled_routes or preview_only or pending or not part_5_4_implemented)
            else "ELIGIBLE_WITH_CONFIRMATION"
        ),
        "decisions": [d.to_dict() for d in decisions],
        "disabled_unreliable_paths": disabled_routes,
        "preview_only_paths": preview_only,
        "confirmation_required_paths": confirm_req,
        "verification_pending_paths": pending,
    }


def is_model_route_restricted(config: JarvisConfig | None, *, domain: str, locale: str) -> tuple[bool, str | None]:
    """Runtime check verifying whether a domain/locale is disabled under ai.evaluation.disabled_model_routes."""
    if config is None or not hasattr(config.ai, "evaluation"):
        return False, None
    disabled = {r.strip().lower() for r in config.ai.evaluation.disabled_model_routes if r.strip()}
    dom = domain.strip().lower()
    loc = locale.strip().lower()
    for pat in (f"{dom}:{loc}", f"{dom}:*", f"*:{loc}", "*:*"):
        if pat in disabled:
            return True, f"Model-assisted route '{pat}' restricted by reliability policy."
    return False, None
