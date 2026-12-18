"""Privacy-safe structured planner operational logging and read-only status inspection."""

from __future__ import annotations

import logging
from typing import Any

from jarvis_lite.brain.planning.authorization import resolve_effective_execution_mode
from jarvis_lite.brain.planning.tool_catalog import ToolCatalogBuilder, compute_policy_revision
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.registry import ToolRegistry


def log_planner_event(
    logger: logging.Logger | None,
    *,
    request_id: str,
    event: str,
    candidate_count: int = 0,
    model_id: str = "",
    validation_status: str = "",
    tool_id: str = "",
    confirmation_status: str = "",
    execution_status: str = "",
    error_code: str | None = None,
    duration_ms: float | None = None,
) -> None:
    """Record strictly operational metadata — never raw prompts, responses, or paths."""
    if logger is None:
        return
    logger.info(
        "ai_planner event=%s req=%s candidates=%d model=%s valid=%s tool=%s confirm=%s exec=%s error=%s ms=%s",
        event,
        request_id or "none",
        candidate_count,
        model_id or "none",
        validation_status or "none",
        tool_id or "none",
        confirmation_status or "none",
        execution_status or "none",
        error_code or "none",
        f"{duration_ms:.2f}" if duration_ms is not None else "none",
    )


def inspect_planner_readiness(
    *,
    config: JarvisConfig | None,
    tool_registry: ToolRegistry,
    model_service: Any = None,
) -> dict[str, Any]:
    """Return read-only planner status without starting llama-server or modifying system state."""
    ai_enabled = bool(config and config.ai.enabled)
    planner_cfg = config.ai.planner if config else None
    planner_enabled = bool(planner_cfg and planner_cfg.enabled)
    model_status = model_service.inspect_status(verify_assets=False) if model_service else {}
    model_flags = model_status.get("flags", {}) if isinstance(model_status, dict) else {}
    assets_avail = bool(model_flags.get("AVAILABLE"))
    eff_mode = resolve_effective_execution_mode(
        config,
        constrained_generation_verified=bool(planner_cfg.structured_generation if planner_cfg else True),
    )

    cat_summary = ToolCatalogBuilder(tool_registry, config).inspect_catalog_summary(only_operational=True)
    return {
        "implemented": True,
        "ai_enabled": ai_enabled,
        "planner_enabled": planner_enabled,
        "assets_available": assets_avail,
        "model_state": model_status.get("state", "UNAVAILABLE") if isinstance(model_status, dict) else "UNAVAILABLE",
        "configured_execution_mode": planner_cfg.execution_mode if planner_cfg else "preview_only",
        "effective_execution_mode": eff_mode.value,
        "structured_generation_enabled": bool(planner_cfg.structured_generation) if planner_cfg else True,
        "require_constrained_generation_for_execution": (
            bool(planner_cfg.require_constrained_generation_for_execution) if planner_cfg else True
        ),
        "max_candidate_tools": int(planner_cfg.max_candidate_tools) if planner_cfg else 6,
        "max_proposal_actions": 1,
        "proposal_ttl_seconds": int(planner_cfg.proposal_ttl_seconds) if planner_cfg else 60,
        "policy_revision": compute_policy_revision(config),
        "eligible_operational_tools": cat_summary["eligible_count"],
        "excluded_tools": cat_summary["excluded_count"],
        "intent_grounding_enabled": bool(planner_cfg.require_intent_grounding) if planner_cfg else True,
        "argument_grounding_enabled": bool(planner_cfg.require_argument_grounding) if planner_cfg else True,
        "confirmation_coordinator_ready": True,
    }
