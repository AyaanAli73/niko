"""Developer CLI for inspecting Part 4.5 workflows, parameters, prerequisites, and policies (read-only)."""

from __future__ import annotations

import argparse
import json
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.apps import ApplicationToolService
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.workflows import WorkflowToolService


def inspect_workflows_payload(*, workflow_id: str | None = None) -> dict[str, Any]:
    root = resolve_project_root()
    mgr = ConfigurationManager(project_root=root)
    snap = mgr.load()
    cfg = snap.config

    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    wf_svc = WorkflowToolService(tool_registry=treg, config_manager=mgr, project_root=root)
    app_reg = ApplicationToolService().registry

    registered_tools = sorted(t.tool_id for t in treg.list_tools() if t.tool_id.startswith("workflows."))
    items = wf_svc.registry.list_available(config=cfg, app_registry=app_reg)

    selected_detail: dict[str, Any] | None = None
    if workflow_id:
        defn = wf_svc.resolve_workflow(workflow_id) if wf_svc.registry.resolve_alias(workflow_id) else None
        if defn is not None:
            selected_detail = {
                "definition": defn.to_dict(),
                "capabilities": wf_svc.registry.get_capabilities(defn.workflow_id, config=cfg, app_registry=app_reg),
            }

    return {
        "schema_version": 1,
        "workflows_enabled": cfg.workflows.enabled,
        "builtin_workflows_enabled": cfg.workflows.builtin_workflows_enabled,
        "custom_workflows_enabled": cfg.workflows.custom_workflows_enabled,
        "registered_workflow_tools": registered_tools,
        "workflows": items,
        "selected_workflow": selected_detail,
        "policies": {
            "require_full_preflight": cfg.workflows.require_full_preflight,
            "require_mutation_plan_confirmation": cfg.workflows.require_mutation_plan_confirmation,
            "verify_required_steps": cfg.workflows.verify_required_steps,
            "automatic_mutation_retries": cfg.workflows.automatic_mutation_retries,
            "allow_nested_workflows": cfg.workflows.allow_nested_workflows,
            "allow_parallel_execution": cfg.workflows.allow_parallel_execution,
            "allow_generated_scripts": cfg.workflows.allow_generated_scripts,
            "allow_automatic_rollback": cfg.workflows.allow_automatic_rollback,
            "allow_automatic_deletion": cfg.workflows.allow_automatic_deletion,
            "persist_execution_history": cfg.workflows.persist_execution_history,
        },
        "limits": {
            "max_registered_workflows": cfg.workflows.max_registered_workflows,
            "max_definition_bytes": cfg.workflows.max_definition_bytes,
            "max_steps": cfg.workflows.max_steps,
            "hard_max_steps": cfg.workflows.hard_max_steps,
            "default_timeout_seconds": cfg.workflows.default_timeout_seconds,
            "max_timeout_seconds": cfg.workflows.max_timeout_seconds,
            "confirmation_timeout_seconds": cfg.workflows.confirmation_timeout_seconds,
            "pending_run_ttl_seconds": cfg.workflows.pending_run_ttl_seconds,
            "max_recent_receipts": cfg.workflows.max_recent_receipts,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 4.5 JARVIS Lite reusable workflows (read-only).")
    parser.add_argument("--list", action="store_true", help="List workflows.")
    parser.add_argument("--workflow", type=str, default=None, help="Inspect specific workflow ID or alias.")
    parser.add_argument("--validate", action="store_true", help="Validate all trusted workflow definitions cleanly.")
    parser.add_argument("--policies", action="store_true", help="Show workflow security policies and limits.")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    args = parser.parse_args(argv)

    payload = inspect_workflows_payload(workflow_id=args.workflow)
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print(f"Workflows Enabled : {payload['workflows_enabled']}")
    print(f"Registered Tools  : {len(payload['registered_workflow_tools'])} ({', '.join(payload['registered_workflow_tools'])})")
    for w in payload["workflows"]:
        print(
            f" - {w['workflow_id']} v{w['version']} | enabled={w['enabled']} | available={w['available']}"
            + (f" | missing_apps={w['missing_applications']}" if w["missing_applications"] else "")
        )
    if args.policies:
        print("Policies:", json.dumps(payload["policies"], indent=2))
    if args.workflow and payload["selected_workflow"]:
        print("Selected Workflow Details:")
        print(json.dumps(payload["selected_workflow"], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
