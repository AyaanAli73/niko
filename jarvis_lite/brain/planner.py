"""Factory wiring Phase 05 Part 5.2 local inference provider cleanly into BrainRouter."""

from __future__ import annotations

import logging
from pathlib import Path

from jarvis_lite.brain.fallback import NullPlannerProvider, PlannerProvider
from jarvis_lite.brain.local_model.inference_service import LocalModelService
from jarvis_lite.brain.model_provider import LlamaCppLocalProvider
from jarvis_lite.config.schema import JarvisConfig


def create_planner_provider(
    *,
    config: JarvisConfig | None,
    project_root: Path | None = None,
    effective_profile: str = "balanced",
    logger: logging.Logger | None = None,
) -> PlannerProvider:
    """Return configured LlamaCppLocalProvider (stays unloaded/lazy until inference) or NullPlannerProvider."""
    if config is None or config.ai.backend != "llama_cpp":
        return NullPlannerProvider()
    svc = LocalModelService(
        config=config,
        project_root=project_root,
        effective_profile=effective_profile,
        logger=logger,
    )
    return LlamaCppLocalProvider(svc)
