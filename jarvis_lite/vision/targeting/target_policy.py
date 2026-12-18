"""Risk classification, preview building, and execution policy checks (Part 8.4)."""

from __future__ import annotations

import re

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.vision.targeting.errors import ScreenTargetingError
from jarvis_lite.vision.targeting.models import (
    ActionPreview,
    SelectedTargetRecord,
    TargetCandidate,
    TargetRiskTier,
)

_HIGH_RISK_RE = re.compile(
    r"\b(?:delete|remove|erase|format|uninstall|purchase|buy|pay|checkout|submit|confirm|upload|install|grant|allow|permission|password|credential|admin|reset)\b",
    re.IGNORECASE,
)
_CONTEXT_SENSITIVE_RE = re.compile(
    r"\b(?:save|save as|send|overwrite|replace|publish|export|close)\b",
    re.IGNORECASE,
)
_HARMLESS_UI_RE = re.compile(
    r"\b(?:apply|search|open|settings|next|back|cancel|ok|refresh|tab|select|view|show|details)\b",
    re.IGNORECASE,
)


def classify_target_risk(candidate: TargetCandidate, requested_action: str = "click") -> TargetRiskTier:
    """Classify risk conservatively by possible operation effect, never just click mechanics."""
    if requested_action in {"find", "inspect", "preview"}:
        return TargetRiskTier.LOW_READ_ONLY

    label = f"{candidate.safe_name} {candidate.automation_id} {candidate.semantic_test_id}".strip()
    if not label:
        return TargetRiskTier.HIGH_RISK_OR_UNKNOWN
    if _HIGH_RISK_RE.search(label):
        return TargetRiskTier.HIGH_RISK_OR_UNKNOWN
    if _CONTEXT_SENSITIVE_RE.search(label):
        return TargetRiskTier.CONTEXT_SENSITIVE
    if _HARMLESS_UI_RE.search(label):
        return TargetRiskTier.LOW_HARMLESS_UI
    return TargetRiskTier.HIGH_RISK_OR_UNKNOWN


def build_action_preview(
    *,
    record: SelectedTargetRecord,
    target_application: str = "",
    verification_method: str = "POST_ACTION_STATE_OBSERVATION",
) -> ActionPreview:
    """Build structured preview & confirmation payload for an exact target."""
    cand = record.candidate
    ctrl_desc = f"{cand.control_role} '{cand.safe_name}'" if cand else record.original_element_reference
    limitations: list[str] = [
        "Fresh foreground, identity, and geometry checks will run immediately before dispatch.",
        "TOCTOU desktop changes between preflight and dispatch cannot be prevented by the OS.",
    ]
    if record.source_backend == "ocr":
        limitations.append("OCR-only candidates lack semantic control identity and cannot be clicked automatically.")
    return ActionPreview(
        target_reference=record.target_reference,
        requested_action=record.requested_action,
        target_application=target_application or (cand.scope_evidence if cand else "Active target"),
        target_control=ctrl_desc,
        target_scope=record.approved_target_scope,
        source_backend=record.source_backend,
        expected_effect=record.expected_effect or f"Activate {ctrl_desc}",
        risk_tier=record.risk_tier,
        verification_method=verification_method,
        limitations=tuple(limitations),
        confirmation_required=True,
    )


def check_execution_policy_enabled(config: JarvisConfig, mechanism: str) -> None:
    """Ensure [screen].observation_only and [screen.execution] allow the requested mechanism."""
    scr = config.screen
    se = scr.execution
    if not scr.enabled:
        raise ScreenTargetingError("FEATURE_DISABLED", "Screen understanding is disabled ([screen].enabled = false).")
    if scr.observation_only:
        raise ScreenTargetingError(
            "FEATURE_DISABLED",
            "Screen interaction is disabled while [screen].observation_only = true.",
        )
    if mechanism == "uia_invoke":
        if not se.enable_uia_invoke and not se.enable_semantic_clicking:
            raise ScreenTargetingError(
                "FEATURE_DISABLED",
                "UIA invocation is disabled ([screen.execution].enable_uia_invoke = false).",
            )
    elif mechanism in {"physical_click", "browser_click"}:
        if not se.enable_semantic_clicking:
            raise ScreenTargetingError(
                "FEATURE_DISABLED",
                "Semantic clicking is disabled ([screen.execution].enable_semantic_clicking = false).",
            )
