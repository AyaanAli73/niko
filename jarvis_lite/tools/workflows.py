"""Public facade (`workflows`) coordinating workflow registry, preflight, execution, resume, and undo."""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.config.schema import WorkflowsConfig
from jarvis_lite.tools.context import ExecutionContext
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.executor import WorkflowEngine
from jarvis_lite.tools.workflow_control.loader import load_trusted_workflows
from jarvis_lite.tools.workflow_control.models import (
    PendingParameterPrompt,
    UndoExecutionResult,
    WorkflowDefinition,
    WorkflowExecutionReceipt,
)
from jarvis_lite.tools.workflow_control.registry import WorkflowRegistry


class WorkflowToolService:
    """Service-layer facade managing trusted declarative workflows and session state."""

    def __init__(
        self,
        *,
        tool_registry: ToolRegistry,
        config_manager: ConfigurationManager | None = None,
        workflows_config: WorkflowsConfig | None = None,
        project_root: Path | None = None,
        workflow_registry: WorkflowRegistry | None = None,
    ) -> None:
        self._project_root = (
            project_root
            or (getattr(config_manager, "_project_root", None) if config_manager is not None else None)
            or resolve_project_root()
        )
        if workflows_config is None:
            mgr = config_manager or ConfigurationManager(project_root=self._project_root)
            if config_manager is None:
                mgr.load()
            workflows_config = mgr.get_config().workflows

        self._tools = tool_registry
        self._cfg = workflows_config
        self._registry = workflow_registry or WorkflowRegistry(
            tool_registry=tool_registry,
            max_workflows=workflows_config.max_registered_workflows,
        )
        if not self._registry.list_workflows():
            self.reload_trusted_definitions()
        self._engine = WorkflowEngine(
            tool_registry=tool_registry,
            workflows_config=workflows_config,
            project_root=self._project_root,
        )
        self._prompt_lock = threading.Lock()
        self._pending_prompts: dict[str, PendingParameterPrompt] = {}

    @property
    def registry(self) -> WorkflowRegistry:
        return self._registry

    @property
    def engine(self) -> WorkflowEngine:
        return self._engine

    def reload_trusted_definitions(self) -> int:
        defs = load_trusted_workflows(
            project_root=self._project_root,
            workflows_config=self._cfg,
            tool_registry=self._tools,
        )
        self._registry.clear()
        for d in defs:
            self._registry.register(d)
        return len(defs)

    def resolve_workflow(self, workflow_id_or_alias: str) -> WorkflowDefinition:
        defn = self._registry.resolve_alias(workflow_id_or_alias)
        if defn is None:
            raise WorkflowControlError(
                "WORKFLOW_NOT_FOUND",
                f"Workflow '{workflow_id_or_alias}' is not registered.",
            )
        if not self._cfg.enabled or not defn.enabled:
            raise WorkflowControlError(
                "WORKFLOW_DISABLED",
                f"Workflow '{defn.workflow_id}' is disabled by configuration.",
            )
        return defn

    def cancel_active_workflow(self) -> bool:
        return self._engine.cancel_active()

    def clear_session_state(self) -> None:
        self._engine.clear_session_state()
        with self._prompt_lock:
            self._pending_prompts.clear()

    def record_missing_parameter_prompt(
        self,
        *,
        session_id: str,
        workflow_id: str,
        missing_parameter: str,
        partial_parameters: dict[str, Any],
        prompt_message: str,
        ttl_seconds: float = 120.0,
    ) -> PendingParameterPrompt:
        p = PendingParameterPrompt(
            prompt_id=f"wfpmt_{uuid.uuid4().hex[:10]}",
            session_id=session_id,
            workflow_id=workflow_id,
            missing_parameter=missing_parameter,
            partial_parameters=dict(partial_parameters),
            prompt_message=prompt_message,
            expires_at_monotonic=time.monotonic() + ttl_seconds,
        )
        with self._prompt_lock:
            self._pending_prompts[session_id] = p
        return p

    def list_workflows(self, *, context: ExecutionContext | None = None) -> list[dict[str, Any]]:
        cfg = context.config_snapshot.config if (context is not None and context.config_snapshot is not None) else None
        apps = context.services.get("apps") if context is not None else None
        app_reg = apps.registry if (apps is not None and hasattr(apps, "registry")) else None
        return self._registry.list_available(config=cfg, app_registry=app_reg)

    def inspect_workflow(self, workflow_id: str, *, context: ExecutionContext | None = None) -> dict[str, Any]:
        defn = self._registry.resolve_alias(workflow_id)
        if defn is None:
            raise WorkflowControlError("WORKFLOW_NOT_FOUND", f"Workflow '{workflow_id}' is not registered.")
        cfg = context.config_snapshot.config if (context is not None and context.config_snapshot is not None) else None
        apps = context.services.get("apps") if context is not None else None
        app_reg = apps.registry if (apps is not None and hasattr(apps, "registry")) else None
        caps = self._registry.get_capabilities(defn.workflow_id, config=cfg, app_registry=app_reg)
        return {
            "definition": defn.to_dict(),
            "capabilities": caps,
        }

    def preview(
        self,
        *,
        workflow_id: str,
        parameters: dict[str, Any] | None = None,
        context: ExecutionContext,
    ) -> dict[str, Any]:
        defn = self.resolve_workflow(workflow_id)
        try:
            return self._engine.preview(defn, parameters, context=context)
        except WorkflowControlError as exc:
            if exc.error_code == "WORKFLOW_PARAMETER_MISSING":
                self.record_missing_parameter_prompt(
                    session_id=context.session_id,
                    workflow_id=defn.workflow_id,
                    missing_parameter=str(exc.details.get("missing_parameter") or ""),
                    partial_parameters=dict(parameters or {}),
                    prompt_message=exc.message,
                )
            raise

    def run(
        self,
        *,
        workflow_id: str,
        parameters: dict[str, Any] | None = None,
        tool_executor: Any,
        context: ExecutionContext,
        confirmation_reference: str | None = None,
        plan_id: str | None = None,
    ) -> WorkflowExecutionReceipt:
        defn = self.resolve_workflow(workflow_id)
        try:
            return self._engine.run(
                defn,
                parameters,
                tool_executor=tool_executor,
                context=context,
                confirmation_reference=confirmation_reference,
                plan_id=plan_id,
            )
        except WorkflowControlError as exc:
            if exc.error_code == "WORKFLOW_PARAMETER_MISSING":
                self.record_missing_parameter_prompt(
                    session_id=context.session_id,
                    workflow_id=defn.workflow_id,
                    missing_parameter=str(exc.details.get("missing_parameter") or ""),
                    partial_parameters=dict(parameters or {}),
                    prompt_message=exc.message,
                )
            raise

    def resume(
        self,
        *,
        run_id: str,
        tool_executor: Any,
        context: ExecutionContext,
        confirmation_reference: str | None = None,
        step_confirmation_reference: str | None = None,
    ) -> WorkflowExecutionReceipt:
        rec = self._engine.get_receipt(run_id, session_id=context.session_id)
        defn = self.resolve_workflow(rec.workflow_id)
        return self._engine.resume(
            run_id,
            current_definition=defn,
            tool_executor=tool_executor,
            context=context,
            confirmation_reference=confirmation_reference,
            step_confirmation_reference=step_confirmation_reference,
        )

    def status(self, *, run_ref: str = "last", context: ExecutionContext) -> dict[str, Any]:
        return self._engine.get_receipt(run_ref, session_id=context.session_id).to_public_dict()

    def history(self, *, context: ExecutionContext, limit: int = 10) -> list[dict[str, Any]]:
        return self._engine.list_history(session_id=context.session_id, limit=limit)

    def preview_undo(self, *, run_ref: str = "last", context: ExecutionContext) -> dict[str, Any]:
        return self._engine.preview_undo(run_ref=run_ref, context=context)

    def execute_undo(
        self,
        *,
        run_ref: str = "last",
        undo_id: str,
        tool_executor: Any,
        context: ExecutionContext,
        confirmation_reference: str | None = None,
    ) -> UndoExecutionResult:
        return self._engine.execute_undo(
            run_ref=run_ref,
            undo_id=undo_id,
            tool_executor=tool_executor,
            context=context,
            confirmation_reference=confirmation_reference,
        )
