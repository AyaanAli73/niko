"""Validation facade enforcing execution isolation between routing and execution."""

from __future__ import annotations

from typing import Any

from jarvis_lite.brain.models import ToolProposal
from jarvis_lite.brain.schemas import ProposalValidationResult, validate_tool_proposal
from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.registry import ToolRegistry


def build_validated_proposal(
    tool_id: str,
    arguments: dict[str, Any],
    *,
    tool_registry: ToolRegistry,
    config: JarvisConfig | None = None,
    dry_run: bool = False,
    metadata: dict[str, Any] | None = None,
) -> tuple[ToolProposal | None, ProposalValidationResult]:
    """Validate and construct an immutable ToolProposal without executing its handler."""
    res = validate_tool_proposal(
        tool_id,
        arguments,
        tool_registry=tool_registry,
        config=config,
        dry_run=dry_run,
    )
    if not res.valid or res.tool_definition is None or res.validated_arguments is None:
        return None, res

    proposal = ToolProposal(
        tool_id=res.tool_definition.tool_id,
        arguments=res.validated_arguments,
        dry_run=dry_run,
        metadata=dict(metadata or {}),
    )
    return proposal, res
