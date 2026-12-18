"""Privacy-safe routing metadata logging and read-only diagnostics."""

from __future__ import annotations

import logging
from typing import Any

from jarvis_lite.brain.models import RoutingDecision


def log_routing_decision(logger: logging.Logger | None, decision: RoutingDecision) -> None:
    """Emit operational metadata only — excludes raw queries, paths, and text payloads."""
    if logger is None:
        return
    tool_id = decision.tool_proposal.tool_id if decision.tool_proposal else (decision.existing_command_id or "none")
    logger.info(
        "brain_route request_id=%s status=%s route_type=%s intent=%s rule=%s tool=%s error=%s duration_ms=%.2f",
        decision.request_id,
        decision.status.value,
        decision.route_type.value,
        decision.intent_id or "none",
        decision.matched_rule_id or "none",
        tool_id,
        decision.error_code or "none",
        decision.duration_ms,
    )


def summarize_router_capabilities(router: Any) -> dict[str, Any]:
    """Return safe diagnostic metadata suitable for `doctor` and CLI inspection."""
    return router.inspect_capabilities()
