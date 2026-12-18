"""Safe recovery, non-destructive undo eligibility assessment, and verified rename compensation."""

from __future__ import annotations

import os
import stat
import uuid
from pathlib import Path
from typing import Any

from jarvis_lite.tools.context import ExecutionContext
from jarvis_lite.tools.contracts import ActionResultStatus, ToolRequest
from jarvis_lite.tools.file_control.mutations.models import FileObjectIdentity
from jarvis_lite.tools.file_control.reparse_guard import inspect_stat_safety
from jarvis_lite.tools.file_control.tool_handlers import _files_service
from jarvis_lite.tools.workflow_control.errors import WorkflowControlError
from jarvis_lite.tools.workflow_control.models import (
    RecoveryOption,
    StepExecutionReceipt,
    StepStatus,
    UndoEligibilityCategory,
    UndoExecutionResult,
    UndoOption,
    WorkflowExecutionReceipt,
)


def _extract_mutation_receipt(step: StepExecutionReceipt) -> dict[str, Any] | None:
    rec = step.observed_state.get("receipt")
    return rec if isinstance(rec, dict) else None


def assess_undo_and_recovery(
    receipt: WorkflowExecutionReceipt,
    *,
    context: ExecutionContext | None = None,
) -> tuple[list[UndoOption], list[RecoveryOption]]:
    """Inspect verified step receipts and live disk state to build honest recovery & undo options (read-only)."""
    undo_options: list[UndoOption] = []
    recovery_options: list[RecoveryOption] = []

    cfg = context.config_snapshot.config if (context is not None and context.config_snapshot is not None) else None
    files_svc = _files_service(context) if context is not None else None
    root_reg = files_svc.search_service.root_registry if files_svc is not None else None

    for st in receipt.step_receipts:
        if st.status not in {StepStatus.VERIFIED, StepStatus.COMPLETED_UNVERIFIED}:
            continue

        uid = f"undo_{st.step_id}"

        if st.tool_id in {"files.create_folder", "files.create_file", "files.create_text"}:
            rel = st.observed_state.get("relative_path") or ""
            rt = st.observed_state.get("root") or ""
            undo_options.append(
                UndoOption(
                    undo_id=uid,
                    step_id=st.step_id,
                    tool_id=st.tool_id,
                    category=UndoEligibilityCategory.MANUAL_RECOVERY_AVAILABLE,
                    description=(
                        f"Created '{rt}/{rel}'; automatic deletion is strictly disabled in Phase 04. Remove manually if unwanted."
                    ),
                    executable=False,
                    requires_confirmation=False,
                )
            )
            recovery_options.append(
                RecoveryOption(
                    option_id=f"rec_{st.step_id}",
                    kind="manual_cleanup",
                    description=f"Verify or manually remove created entry '{rt}/{rel}'.",
                    target_step_id=st.step_id,
                )
            )

        elif st.tool_id == "files.initialize_text":
            rel = st.observed_state.get("relative_path") or ""
            rt = st.observed_state.get("root") or ""
            undo_options.append(
                UndoOption(
                    undo_id=uid,
                    step_id=st.step_id,
                    tool_id=st.tool_id,
                    category=UndoEligibilityCategory.MANUAL_RECOVERY_AVAILABLE,
                    description=f"Initialized empty file '{rt}/{rel}' with starter text; inspect or delete manually if unneeded.",
                    executable=False,
                    requires_confirmation=False,
                )
            )

        elif st.tool_id in {"files.append_text", "files.replace_text", "files.replace_content"}:
            rel = st.observed_state.get("relative_path") or ""
            b_ref = st.observed_state.get("backup_reference")
            b_note = "verified pre-edit backup recorded" if b_ref else "no backup recorded"
            undo_options.append(
                UndoOption(
                    undo_id=uid,
                    step_id=st.step_id,
                    tool_id=st.tool_id,
                    category=UndoEligibilityCategory.MANUAL_RECOVERY_AVAILABLE,
                    description=f"Text edit on '{rel}' ({b_note}); automatic backup restoration is disabled in Phase 04.",
                    executable=False,
                    backup_reference=dict(b_ref) if isinstance(b_ref, dict) else None,
                    requires_confirmation=False,
                )
            )
            if isinstance(b_ref, dict):
                recovery_options.append(
                    RecoveryOption(
                        option_id=f"rec_backup_{st.step_id}",
                        kind="manual_restore",
                        description=f"Review verified backup '{b_ref.get('backup_id')}' for '{rel}'.",
                        target_step_id=st.step_id,
                    )
                )

        elif st.tool_id in {"files.rename_file", "files.rename_folder"}:
            mrec = _extract_mutation_receipt(st)
            if not mrec or not mrec.get("source_relative_path") or not mrec.get("destination_relative_path"):
                undo_options.append(
                    UndoOption(
                        undo_id=uid,
                        step_id=st.step_id,
                        tool_id=st.tool_id,
                        category=UndoEligibilityCategory.UNSUPPORTED,
                        description="Rename receipt incomplete; cannot propose automatic rename-back.",
                        executable=False,
                    )
                )
                continue

            rt_id = str(mrec.get("root_id") or "")
            src_rel = str(mrec["source_relative_path"])
            dst_rel = str(mrec["destination_relative_path"])
            orig_name = Path(src_rel).name
            dest_after = mrec.get("destination_identity_after")

            conflict: str | None = None
            cat = UndoEligibilityCategory.REVERSIBLE_WITH_VALIDATION
            perm_needed = "files.rename_file" if st.tool_id == "files.rename_file" else "files.rename_folder"
            root_flag = "allow_rename_file" if st.tool_id == "files.rename_file" else "allow_rename_folder"

            if cfg is not None and root_reg is not None:
                rcfg = cfg.files.roots.get(rt_id)
                if rcfg is None or not rcfg.approved or not getattr(rcfg, root_flag, False):
                    cat = UndoEligibilityCategory.UNSUPPORTED
                    conflict = f"Root '{rt_id}' lacks '{root_flag}' permission for rename reversal."
                else:
                    try:
                        roots = root_reg.resolve_requested_roots(rt_id)
                        r_abs = Path(os.path.abspath(str(roots[0].resolved_path)))
                        dst_abs = r_abs / dst_rel
                        src_abs = r_abs / src_rel
                        if not os.path.lexists(dst_abs):
                            cat = UndoEligibilityCategory.UNSAFE_TARGET_CHANGED
                            conflict = f"Renamed target '{dst_rel}' no longer exists."
                        elif os.path.lexists(src_abs):
                            cat = UndoEligibilityCategory.UNSAFE_TARGET_CHANGED
                            conflict = f"Original name '{src_rel}' is now occupied (overwrite prohibited)."
                        else:
                            live_st = os.lstat(dst_abs)
                            safety = inspect_stat_safety(live_st, exists=True)
                            if safety.is_reparse_or_symlink or safety.is_cloud_placeholder:
                                cat = UndoEligibilityCategory.UNSAFE_TARGET_CHANGED
                                conflict = "Target changed to reparse point or placeholder."
                            elif isinstance(dest_after, dict):
                                cur_ident = FileObjectIdentity.from_stat(
                                    live_st,
                                    entry_type="directory" if stat.S_ISDIR(live_st.st_mode) else "file",
                                    is_reparse_or_symlink=False,
                                )
                                if (
                                    dest_after.get("file_index") is not None
                                    and cur_ident.file_index != dest_after.get("file_index")
                                ):
                                    cat = UndoEligibilityCategory.UNSAFE_TARGET_CHANGED
                                    conflict = "Renamed object identity changed since workflow completion."
                    except Exception:  # noqa: BLE001
                        cat = UndoEligibilityCategory.UNSAFE_TARGET_CHANGED
                        conflict = "Failed to revalidate current destination identity."

            undo_options.append(
                UndoOption(
                    undo_id=uid,
                    step_id=st.step_id,
                    tool_id=st.tool_id,
                    category=cat,
                    description=(
                        f"Eligible for confirmed rename reversal: '{dst_rel}' -> '{orig_name}' in '{rt_id}'."
                        if conflict is None
                        else conflict
                    ),
                    executable=(cat == UndoEligibilityCategory.REVERSIBLE_WITH_VALIDATION),
                    compensation_tool_id=st.tool_id,
                    compensation_arguments={
                        "root": rt_id,
                        "source_relative_path": dst_rel,
                        "new_name": orig_name,
                    },
                    expected_target_identity=dict(dest_after) if isinstance(dest_after, dict) else None,
                    requires_confirmation=True,
                    conflict_reason=conflict,
                    required_permissions=(perm_needed,),
                )
            )

        elif st.tool_id in {"apps.open", "documents.open"}:
            undo_options.append(
                UndoOption(
                    undo_id=uid,
                    step_id=st.step_id,
                    tool_id=st.tool_id,
                    category=UndoEligibilityCategory.NO_UNDO_REQUIRED,
                    description=f"Application/document activation ('{st.tool_id}') does not require automatic close; close manually if desired.",
                    executable=False,
                    requires_confirmation=False,
                )
            )

        elif st.tool_id == "audio.set_volume":
            undo_options.append(
                UndoOption(
                    undo_id=uid,
                    step_id=st.step_id,
                    tool_id=st.tool_id,
                    category=UndoEligibilityCategory.MANUAL_RECOVERY_AVAILABLE,
                    description="Audio level adjusted; restore previous volume manually or via 'set volume' command.",
                    executable=False,
                )
            )

    return undo_options, recovery_options


class UndoEligibilityService:
    """Assesses live undo eligibility and runs single confirmed no-overwrite compensation via ToolExecutor."""

    def preview_undo(
        self,
        receipt: WorkflowExecutionReceipt,
        *,
        context: ExecutionContext | None = None,
    ) -> dict[str, Any]:
        opts, recs = assess_undo_and_recovery(receipt, context=context)
        executable_opts = [o.to_public_dict() for o in opts if o.executable]
        manual_or_unsupported = [o.to_public_dict() for o in opts if not o.executable]
        return {
            "run_id": receipt.run_id,
            "workflow_id": receipt.workflow_id,
            "workflow_status": receipt.status.value,
            "automatic_rollback_supported": False,
            "executable_compensation_count": len(executable_opts),
            "executable_options": executable_opts,
            "non_executable_or_manual": manual_or_unsupported,
            "recovery_options": [r.to_dict() for r in recs],
            "message": (
                f"Found {len(executable_opts)} eligible confirmed compensation option(s)."
                if executable_opts
                else "Sir, automatic cleanup supported nahi hai. Main available recovery options dikha sakta hoon."
            ),
        }

    def execute_undo(
        self,
        receipt: WorkflowExecutionReceipt,
        *,
        undo_id: str,
        tool_executor: Any,
        context: ExecutionContext,
        confirmation_reference: str | None = None,
    ) -> UndoExecutionResult:
        """Execute ONE reviewed, live-validated compensation option cleanly via ToolExecutor."""
        if context.cancellation_token.is_set():
            raise WorkflowControlError("CANCELLED", "Undo execution cancelled before execution.")

        opts, _ = assess_undo_and_recovery(receipt, context=context)
        chosen = next((o for o in opts if o.undo_id == undo_id or o.step_id == undo_id), None)
        if chosen is None:
            raise WorkflowControlError(
                "WORKFLOW_UNDO_UNSUPPORTED",
                f"Undo option '{undo_id}' was not found on workflow run '{receipt.run_id}'.",
            )
        if not chosen.executable or not chosen.compensation_tool_id:
            raise WorkflowControlError(
                "WORKFLOW_UNDO_CONFLICT" if chosen.category == UndoEligibilityCategory.UNSAFE_TARGET_CHANGED else "WORKFLOW_UNDO_UNSUPPORTED",
                chosen.conflict_reason or chosen.description,
            )

        req = ToolRequest(
            request_id=f"undo_{uuid.uuid4().hex[:10]}",
            tool_id=chosen.compensation_tool_id,
            arguments=dict(chosen.compensation_arguments),
            confirmation_reference=confirmation_reference,
        )
        res = tool_executor.execute(req, context)
        if res.status == ActionResultStatus.NEEDS_CONFIRMATION:
            return UndoExecutionResult(
                undo_receipt_id=f"undorec_{uuid.uuid4().hex[:10]}",
                originating_run_id=receipt.run_id,
                undo_id=chosen.undo_id,
                step_id=chosen.step_id,
                status="NEEDS_CONFIRMATION",
                compensation_tool_id=chosen.compensation_tool_id,
                verified=False,
                message=res.safe_message,
                error_code="WORKFLOW_UNDO_CONFIRMATION_REQUIRED",
                observed_state={
                    "tool_confirmation_reference": res.confirmation_reference,
                    "undo_id": chosen.undo_id,
                },
            )

        ok = res.status == ActionResultStatus.OK and bool(res.verification.get("verified"))
        return UndoExecutionResult(
            undo_receipt_id=f"undorec_{uuid.uuid4().hex[:10]}",
            originating_run_id=receipt.run_id,
            undo_id=chosen.undo_id,
            step_id=chosen.step_id,
            status="VERIFIED" if ok else "FAILED",
            compensation_tool_id=chosen.compensation_tool_id,
            verified=ok,
            message=res.safe_message,
            error_code=res.error_code,
            observed_state=dict(res.observed_state),
        )
