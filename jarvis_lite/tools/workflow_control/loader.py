"""Trusted workflow definition loader (approved builtin/config directories only; never downloads/temp)."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.config.schema import WorkflowsConfig
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.models import WorkflowDefinition
from jarvis_lite.tools.workflow_control.schema import (
    parse_and_validate_workflow_dict,
    parse_workflow_json_bytes,
)


def _load_directory_definitions(
    directory: Path,
    *,
    source: str,
    tool_registry: ToolRegistry | None,
    workflows_config: WorkflowsConfig,
) -> list[WorkflowDefinition]:
    if not directory.is_dir():
        return []
    results: list[WorkflowDefinition] = []
    for path in sorted(directory.glob("*.json")):
        if not path.is_file() or path.is_symlink():
            continue
        raw_bytes = path.read_bytes()
        raw_dict = parse_workflow_json_bytes(raw_bytes, max_bytes=workflows_config.max_definition_bytes)
        defn = parse_and_validate_workflow_dict(
            raw_dict,
            source=source,
            tool_registry=tool_registry,
            workflows_config=workflows_config,
        )
        results.append(defn)
    return results


def load_trusted_workflows(
    *,
    project_root: Path | None = None,
    workflows_config: WorkflowsConfig | None = None,
    tool_registry: ToolRegistry | None = None,
) -> list[WorkflowDefinition]:
    """Load reviewed built-in workflows and optional trusted custom definitions cleanly."""
    root = (project_root or resolve_project_root()).resolve()
    cfg = workflows_config or WorkflowsConfig()
    loaded: list[WorkflowDefinition] = []

    if cfg.builtin_workflows_enabled:
        builtin_dir = (root / "config" / "workflows").resolve()
        loaded.extend(
            _load_directory_definitions(
                builtin_dir,
                source="builtin",
                tool_registry=tool_registry,
                workflows_config=cfg,
            )
        )

    if cfg.custom_workflows_enabled:
        rel_custom = str(cfg.custom_workflows_directory or "").replace("/", "\\").lower()
        if ".." in rel_custom or rel_custom.startswith(("\\", "/")) or ":" in rel_custom or "downloads" in rel_custom:
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", "Untrusted custom_workflows_directory rejected.")
        custom_dir = (root / cfg.custom_workflows_directory).resolve()
        try:
            custom_dir.relative_to(root)
        except ValueError as exc:
            raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", "Custom workflows dir escaped project root.") from exc
        loaded.extend(
            _load_directory_definitions(
                custom_dir,
                source="custom_config",
                tool_registry=tool_registry,
                workflows_config=cfg,
            )
        )

    if len(loaded) > cfg.max_registered_workflows:
        raise WorkflowControlError(
            "WORKFLOW_DEFINITION_INVALID",
            f"Loaded {len(loaded)} workflows exceeding max_registered_workflows={cfg.max_registered_workflows}.",
        )
    return loaded
