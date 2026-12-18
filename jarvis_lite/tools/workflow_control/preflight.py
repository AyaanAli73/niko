"""Whole-workflow read-only preflight with symbolic future-path validation and collision detection."""

from __future__ import annotations

import os
from pathlib import Path

from jarvis_lite.core.resource_budget import ResourceBudgetManager, take_resource_snapshot
from jarvis_lite.tools.application_registry.models import DiscoveryAvailability
from jarvis_lite.tools.availability import evaluate_tool_availability
from jarvis_lite.tools.context import ExecutionContext
from jarvis_lite.tools.document_control.document_types import classify_document_extension
from jarvis_lite.tools.document_control.errors import DocumentControlError
from jarvis_lite.tools.file_control.editing.eligibility import check_text_extension_eligible
from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.mutations.errors import FileMutationError
from jarvis_lite.tools.file_control.mutations.filename_validator import (
    validate_new_file_name_and_extension,
    validate_single_component_name,
)
from jarvis_lite.tools.file_control.path_validator import validate_approved_subpath
from jarvis_lite.tools.file_control.tool_handlers import _files_service
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.workflow_control.models import (
    CompiledWorkflowPlan,
    PreflightIssue,
    PreflightReport,
    WorkflowDefinition,
)


def _check_app_available(app_alias: str, context: ExecutionContext) -> bool:
    apps_svc = context.services.get("apps")
    if apps_svc is not None and hasattr(apps_svc, "registry"):
        reg = apps_svc.registry
    else:
        from jarvis_lite.tools.apps import ApplicationToolService

        apps_svc = ApplicationToolService()
        reg = apps_svc.registry
    defn = reg.get(app_alias) or reg.resolve_alias(app_alias)
    if defn is None:
        return False
    disc = reg.discover_one(defn.app_id)
    return disc is not None and disc.availability == DiscoveryAvailability.AVAILABLE


def run_workflow_preflight(
    plan: CompiledWorkflowPlan,
    *,
    definition: WorkflowDefinition,
    tool_registry: ToolRegistry,
    context: ExecutionContext,
) -> PreflightReport:
    """Validate tools, permissions, apps, approved roots, symbolic future paths, and collisions without mutating."""
    issues: list[PreflightIssue] = []
    missing_perms: list[str] = []
    missing_apps: list[str] = []
    collisions: list[str] = []
    symbolic_paths: list[str] = []
    warnings: list[str] = []

    cfg = context.config_snapshot.config if context.config_snapshot is not None else None
    if cfg is not None and not cfg.workflows.enabled:
        issues.append(
            PreflightIssue(
                category="feature",
                step_id=None,
                error_code="WORKFLOW_DISABLED",
                message="Workflows subsystem is disabled in configuration ('[workflows].enabled = false').",
                remediation="Set [workflows].enabled = true in config.",
            )
        )

    files_svc = _files_service(context) if context.services.get("files") is not None or cfg is not None else None
    root_reg = files_svc.search_service.root_registry if files_svc is not None else None
    proj_root = getattr(files_svc.search_service, "_project_root", None) if files_svc is not None else None

    # Symbolic future outputs tracked across steps so folder -> child file preflight works without mkdir
    planned_folders: dict[str, tuple[str, str]] = {}  # step_id -> (root_id, rel_path)
    planned_files: dict[str, tuple[str, str]] = {}    # step_id -> (root_id, rel_path)
    checked_apps: dict[str, bool] = {}

    for step in plan.resolved_steps:
        if context.cancellation_token.is_set():
            issues.append(
                PreflightIssue(
                    category="cancellation",
                    step_id=step.step_id,
                    error_code="CANCELLED",
                    message="Workflow preflight cancelled.",
                )
            )
            break

        if not step.active:
            continue

        t_def = tool_registry.get(step.tool_id)
        if t_def is None:
            issues.append(
                PreflightIssue(
                    category="tool",
                    step_id=step.step_id,
                    error_code="WORKFLOW_TOOL_UNAVAILABLE",
                    message=f"Tool '{step.tool_id}' is not registered.",
                )
            )
            continue

        avail = evaluate_tool_availability(t_def, cfg)
        if not avail.operational:
            issues.append(
                PreflightIssue(
                    category="tool",
                    step_id=step.step_id,
                    error_code=avail.error_code or "WORKFLOW_TOOL_UNAVAILABLE",
                    message=f"Step '{step.step_id}' ({step.tool_id}) unavailable: {avail.reason}",
                    remediation=avail.remediation,
                    blocking=step.required,
                )
            )

        deny_unk = cfg.permissions.deny_unknown_permissions if cfg is not None else True
        perm_dec = context.permission_service.evaluate(
            t_def,
            config=cfg,
            input_source=context.input_source,
            dry_run=False,
            deny_unknown_permissions=deny_unk,
        )
        if not perm_dec.allowed and perm_dec.reason_code != "CONFIRMATION_REQUIRED":
            missing_perms.extend(t_def.required_permissions)
            issues.append(
                PreflightIssue(
                    category="permission",
                    step_id=step.step_id,
                    error_code="WORKFLOW_PERMISSION_DENIED",
                    message=perm_dec.safe_message,
                    blocking=step.required,
                )
            )

        # Required external application check BEFORE first filesystem mutation
        app_alias = step.requires_app or (
            str(step.resolved_static_arguments["alias"])
            if step.tool_id == "apps.open" and "alias" in step.resolved_static_arguments
            else None
        )
        if app_alias:
            if app_alias not in checked_apps:
                checked_apps[app_alias] = _check_app_available(app_alias, context)
            if not checked_apps[app_alias]:
                if step.required:
                    missing_apps.append(app_alias)
                    issues.append(
                        PreflightIssue(
                            category="application",
                            step_id=step.step_id,
                            error_code="NOT_INSTALLED",
                            message=f"Required application '{app_alias}' for step '{step.step_id}' is not installed.",
                            remediation=f"Install or configure '{app_alias}' before running '{plan.workflow_id}'.",
                            blocking=True,
                        )
                    )
                else:
                    warnings.append(f"Optional application '{app_alias}' for step '{step.step_id}' is not installed.")

        # Root + filesystem permission + collision + symbolic parent validation
        args = step.resolved_static_arguments
        out_refs = step.unresolved_output_refs
        root_name = args.get("root")

        if root_name and cfg is not None and root_reg is not None:
            try:
                roots = root_reg.resolve_requested_roots(str(root_name))
                if len(roots) != 1 or not roots[0].is_searchable or roots[0].resolved_path is None:
                    raise FileControlError("ROOT_NOT_APPROVED", f"Root '{root_name}' is not approved.")
                r_obj = roots[0]
                rcfg = cfg.files.roots.get(r_obj.root_id)
                if rcfg is None or not rcfg.approved:
                    raise FileControlError("ROOT_NOT_APPROVED", f"Root '{r_obj.root_id}' is not approved.")
                root_abs = Path(os.path.abspath(str(r_obj.resolved_path)))
            except FileControlError as exc:
                missing_perms.append(f"files.roots.{root_name}.approved")
                issues.append(
                    PreflightIssue(
                        category="filesystem",
                        step_id=step.step_id,
                        error_code=exc.error_code,
                        message=exc.message,
                        remediation=f"Approve [files.roots.{root_name}] in configuration cleanly.",
                        blocking=True,
                    )
                )
                continue

            if step.tool_id == "files.create_folder":
                if not rcfg.allow_create_folder:
                    missing_perms.append(f"files.roots.{r_obj.root_id}.allow_create_folder")
                    issues.append(
                        PreflightIssue(
                            category="permission",
                            step_id=step.step_id,
                            error_code="FILE_WRITE_PERMISSION_DENIED",
                            message=f"Root '{r_obj.root_id}' lacks allow_create_folder permission.",
                            blocking=True,
                        )
                    )
                else:
                    folder_name = str(args.get("name") or "")
                    try:
                        validate_single_component_name(folder_name, item_label="folder name")
                        rel_parent = str(args.get("relative_parent") or "").strip()
                        rel_dest = f"{rel_parent}/{folder_name}".strip("/") if rel_parent else folder_name
                        dest_abs = validate_approved_subpath(root_abs, rel_dest, project_root=proj_root, allow_reparse_points=False)
                        if os.path.lexists(dest_abs):
                            collisions.append(f"{r_obj.root_id}/{rel_dest}")
                            issues.append(
                                PreflightIssue(
                                    category="collision",
                                    step_id=step.step_id,
                                    error_code="DESTINATION_ALREADY_EXISTS",
                                    message=f"Sir, '{rel_dest}' folder pehle se available hai. Existing folder modify nahi hoga.",
                                    blocking=True,
                                )
                            )
                        else:
                            planned_folders[step.step_id] = (r_obj.root_id, rel_dest)
                            symbolic_paths.append(f"{r_obj.root_id}/{rel_dest}/")
                    except (FileMutationError, FileControlError) as exc:
                        issues.append(
                            PreflightIssue(
                                category="filesystem",
                                step_id=step.step_id,
                                error_code=exc.error_code,
                                message=exc.message,
                                blocking=True,
                            )
                        )

            elif step.tool_id in {"files.create_file", "files.create_text"}:
                needed_perm = not rcfg.allow_create_file or (step.tool_id == "files.create_text" and not rcfg.allow_content_initialize)
                if needed_perm:
                    if not rcfg.allow_create_file:
                        missing_perms.append(f"files.roots.{r_obj.root_id}.allow_create_file")
                    if step.tool_id == "files.create_text" and not rcfg.allow_content_initialize:
                        missing_perms.append(f"files.roots.{r_obj.root_id}.allow_content_initialize")
                    issues.append(
                        PreflightIssue(
                            category="permission",
                            step_id=step.step_id,
                            error_code="FILE_WRITE_PERMISSION_DENIED",
                            message=f"Root '{r_obj.root_id}' lacks file-creation write permissions.",
                            blocking=True,
                        )
                    )
                else:
                    fname = str(args.get("name") or "")
                    try:
                        validate_new_file_name_and_extension(fname, cfg.files.mutations)
                        if step.tool_id == "files.create_text":
                            check_text_extension_eligible(fname, cfg.files)
                        parent_rel = ""
                        parent_from_plan = False
                        if "relative_parent" in out_refs:
                            p_step, p_fld = out_refs["relative_parent"]
                            if p_step in planned_folders and p_fld == "relative_path":
                                parent_rel = planned_folders[p_step][1]
                                parent_from_plan = True
                            else:
                                issues.append(
                                    PreflightIssue(
                                        category="dependency",
                                        step_id=step.step_id,
                                        error_code="WORKFLOW_OUTPUT_REFERENCE_INVALID",
                                        message=f"Symbolic parent output '{p_step}.{p_fld}' has no planned directory.",
                                        blocking=True,
                                    )
                                )
                        else:
                            parent_rel = str(args.get("relative_parent") or "").strip()

                        rel_dest = f"{parent_rel}/{fname}".strip("/") if parent_rel else fname
                        dest_abs = validate_approved_subpath(root_abs, rel_dest, project_root=proj_root, allow_reparse_points=False)
                        if not parent_from_plan and parent_rel:
                            par_abs = validate_approved_subpath(root_abs, parent_rel, project_root=proj_root, allow_reparse_points=False)
                            if not par_abs.is_dir():
                                issues.append(
                                    PreflightIssue(
                                        category="filesystem",
                                        step_id=step.step_id,
                                        error_code="PARENT_NOT_FOUND",
                                        message=f"Parent directory '{parent_rel}' does not exist.",
                                        blocking=True,
                                    )
                                )
                        if os.path.lexists(dest_abs):
                            collisions.append(f"{r_obj.root_id}/{rel_dest}")
                            issues.append(
                                PreflightIssue(
                                    category="collision",
                                    step_id=step.step_id,
                                    error_code="DESTINATION_ALREADY_EXISTS",
                                    message=f"File '{rel_dest}' already exists; overwriting is forbidden.",
                                    blocking=True,
                                )
                            )
                        else:
                            planned_files[step.step_id] = (r_obj.root_id, rel_dest)
                            symbolic_paths.append(f"{r_obj.root_id}/{rel_dest}")
                    except (FileMutationError, TextControlError, FileControlError) as exc:
                        issues.append(
                            PreflightIssue(
                                category="filesystem",
                                step_id=step.step_id,
                                error_code=exc.error_code,
                                message=exc.message,
                                blocking=True,
                            )
                        )

            elif step.tool_id == "files.initialize_text":
                if not rcfg.allow_content_initialize:
                    missing_perms.append(f"files.roots.{r_obj.root_id}.allow_content_initialize")
                    issues.append(
                        PreflightIssue(
                            category="permission",
                            step_id=step.step_id,
                            error_code="TEXT_WRITE_PERMISSION_DENIED",
                            message=f"Root '{r_obj.root_id}' lacks allow_content_initialize permission.",
                            blocking=True,
                        )
                    )
                if step.requires_source_extensions and not cfg.files.text.allow_source_file_editing:
                    issues.append(
                        PreflightIssue(
                            category="permission",
                            step_id=step.step_id,
                            error_code="TEXT_FILE_UNSUPPORTED",
                            message="Initializing source files requires '[files.text].allow_source_file_editing = true'.",
                            blocking=True,
                        )
                    )

            elif step.tool_id == "documents.open":
                if not rcfg.allow_document_open:
                    missing_perms.append(f"files.roots.{r_obj.root_id}.allow_document_open")
                    issues.append(
                        PreflightIssue(
                            category="permission",
                            step_id=step.step_id,
                            error_code="DOCUMENT_OPEN_PERMISSION_DENIED",
                            message=f"Root '{r_obj.root_id}' lacks allow_document_open permission.",
                            blocking=step.required,
                        )
                    )
                # Validate extension policy for explicit or planned target
                cand_rel = args.get("relative_path")
                if not cand_rel and "relative_path" in out_refs:
                    p_step, _ = out_refs["relative_path"]
                    if p_step in planned_files:
                        cand_rel = planned_files[p_step][1]
                if cand_rel:
                    try:
                        classify_document_extension(str(cand_rel), docs_config=cfg.documents, for_opening=True)
                    except DocumentControlError as exc:
                        issues.append(
                            PreflightIssue(
                                category="filesystem",
                                step_id=step.step_id,
                                error_code=exc.error_code,
                                message=exc.message,
                                blocking=step.required,
                            )
                        )

    # Lightweight resource budget admission check when external processes are launched
    res_dec = "APPROVED"
    if cfg is not None and plan.resource_requirements.get("starts_external_process"):
        rm = context.resource_manager or ResourceBudgetManager(cfg.performance)
        adm = rm.evaluate_operation("command_processing", estimated_ram_mb=None, snapshot=take_resource_snapshot())
        res_dec = adm.decision
        if adm.decision == "REJECTED":
            issues.append(
                PreflightIssue(
                    category="resource",
                    step_id=None,
                    error_code="RESOURCE_INSUFFICIENT",
                    message="; ".join(adm.reasons) or "System resources below required threshold for workflow execution.",
                    blocking=True,
                )
            )

    blocking = [i for i in issues if i.blocking]
    has_mutations = any(
        s.active and s.tool_id in {"files.create_folder", "files.create_file", "files.create_text", "files.initialize_text", "files.append_text", "files.rename_file", "files.rename_folder", "files.replace_text", "files.replace_content"}
        for s in plan.resolved_steps
    )
    conf_req = bool(
        definition.confirmation_policy.get("always_required")
        or (cfg.workflows.require_mutation_plan_confirmation if cfg is not None else True) and has_mutations
    )
    conf_reason = (
        f"Workflow '{definition.display_name}' performs verified filesystem changes and requires confirmation."
        if conf_req
        else None
    )

    return PreflightReport(
        passed=len(blocking) == 0,
        issues=tuple(issues),
        missing_permissions=tuple(sorted(set(missing_perms))),
        missing_applications=tuple(sorted(set(missing_apps))),
        collisions_detected=tuple(collisions),
        symbolic_future_paths=tuple(symbolic_paths),
        planned_side_effects=plan.planned_side_effects,
        confirmation_required=conf_req,
        confirmation_reason=conf_reason,
        resource_decision=res_dec,
        warnings=tuple(warnings),
    )
