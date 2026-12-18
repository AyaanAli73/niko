"""Deterministic multilingual rules for reviewed declarative Part 4.5 workflows."""

from __future__ import annotations

import re
from typing import Any

from jarvis_lite.brain.argument_parser import detect_script_locale
from jarvis_lite.brain.clarification import build_clarification
from jarvis_lite.brain.models import MatchConfidenceClass, NormalizedCommand
from jarvis_lite.brain.rule_registry import RuleDefinition, RuleMatchOutcome, RuleRegistry
from jarvis_lite.tools.workflow_control.workflow_command_parser import parse_workflow_command

_CODING_WS_RE = re.compile(
    r"^(?:(?:prepare|start|open|ready)\s+coding\s+workspace|coding\s+workspace\s+(?:ready\s+karo|open\s+karo|start\s+karo))$",
    re.IGNORECASE,
)
_STUDY_WS_RE = re.compile(
    r"^(?:(?:prepare|start|open|ready)\s+study\s+workspace|study\s+workspace\s+(?:ready\s+karo|open\s+karo|start\s+karo))$",
    re.IGNORECASE,
)
_OPEN_PDF_WF_RE = re.compile(
    r"^(?:open\s+selected\s+pdf\s+workflow|run\s+workflow\s+open_selected_pdf)$",
    re.IGNORECASE,
)

# Maps required parameters per workflow ID so missing required parameters ask clarification cleanly
_REQUIRED_WF_PARAMS: dict[str, tuple[str, ...]] = {
    "python_project_setup": ("root", "project_name"),
    "web_project_setup": ("root", "project_name"),
    "coding_workspace": (),
    "study_workspace": (),
    "open_selected_pdf": (),
}


def _match_workflows(cmd: NormalizedCommand, _deps: dict[str, Any]) -> RuleMatchOutcome | None:
    text = cmd.masked_representation
    loc = detect_script_locale(text)

    if _CODING_WS_RE.match(text):
        return RuleMatchOutcome(
            rule_id="workflows_coding_workspace",
            intent_id="workflow.run",
            locale=loc,
            tool_id="workflows.run",
            arguments={"workflow_id": "coding_workspace"},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("named_workflow_matched:coding_workspace",),
        )
    if _STUDY_WS_RE.match(text):
        return RuleMatchOutcome(
            rule_id="workflows_study_workspace",
            intent_id="workflow.run",
            locale=loc,
            tool_id="workflows.run",
            arguments={"workflow_id": "study_workspace"},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("named_workflow_matched:study_workspace",),
        )
    if _OPEN_PDF_WF_RE.match(text):
        return RuleMatchOutcome(
            rule_id="workflows_open_selected_pdf",
            intent_id="workflow.run",
            locale=loc,
            tool_id="workflows.run",
            arguments={"workflow_id": "open_selected_pdf"},
            confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
            evidence_reasons=("named_workflow_matched:open_selected_pdf",),
        )

    wf_res = parse_workflow_command(cmd.command_representation)
    if not wf_res.matched:
        return None
    if wf_res.is_negated:
        return None
    if wf_res.is_stop_request:
        return RuleMatchOutcome(
            rule_id="workflows_stop",
            intent_id="assistant.stop",
            locale=loc,
            tool_id="automation.stop",
            confidence_class=MatchConfidenceClass.EXACT,
        )
    if wf_res.is_compound:
        return RuleMatchOutcome(
            rule_id="workflows_compound",
            intent_id="workflow.run",
            locale=loc,
            confidence_class=MatchConfidenceClass.NO_MATCH,
            error_code="COMPOUND_COMMAND_UNSUPPORTED",
            unsupported_reason=wf_res.reason or "Unsupported compound workflow request.",
        )

    payload = dict(wf_res.payload)
    if wf_res.command_id == "workflows.run":
        wf_id = str(payload.get("workflow_id") or "")
        params = dict(payload.get("parameters") or {})
        req_params = _REQUIRED_WF_PARAMS.get(wf_id, ())
        missing = tuple(p for p in req_params if not params.get(p))
        if missing:
            return RuleMatchOutcome(
                rule_id="workflows_run_missing_params",
                intent_id="workflow.run",
                locale=loc,
                tool_id="workflows.run",
                confidence_class=MatchConfidenceClass.INCOMPLETE_MATCH,
                clarification=build_clarification(
                    originating_request_id="",
                    missing_slots=missing,
                    question=f"Sir, '{wf_id}' chalane ke liye {', '.join(missing)} batayein.",
                ),
                error_code="CLARIFICATION_REQUIRED",
            )

    intent_map = {
        "workflows.list": "workflow.list",
        "workflows.inspect": "workflow.inspect",
        "workflows.preview": "workflow.preview",
        "workflows.run": "workflow.run",
        "workflows.status": "workflow.status",
        "workflows.history": "workflow.history",
        "workflows.resume": "workflow.resume",
        "workflows.preview_undo": "workflow.preview_undo",
        "workflows.execute_undo": "workflow.undo",
    }
    iid = intent_map.get(wf_res.command_id)
    if not iid:
        return None
    return RuleMatchOutcome(
        rule_id=wf_res.command_id.replace(".", "_"),
        intent_id=iid,
        locale=loc,
        tool_id=wf_res.command_id,
        arguments=payload,
        confidence_class=MatchConfidenceClass.STRONG_RULE_MATCH,
        evidence_reasons=("workflow_command_parsed",),
    )


def register_workflow_rules(registry: RuleRegistry) -> None:
    for rid, iid, tid in (
        ("workflows_list", "workflow.list", "workflows.list"),
        ("workflows_inspect", "workflow.inspect", "workflows.inspect"),
        ("workflows_preview", "workflow.preview", "workflows.preview"),
        ("workflows_run", "workflow.run", "workflows.run"),
        ("workflows_status", "workflow.status", "workflows.status"),
        ("workflows_history", "workflow.history", "workflows.history"),
        ("workflows_resume", "workflow.resume", "workflows.resume"),
        ("workflows_preview_undo", "workflow.preview_undo", "workflows.preview_undo"),
        ("workflows_execute_undo", "workflow.undo", "workflows.execute_undo"),
        ("workflows_coding_workspace", "workflow.run", "workflows.run"),
        ("workflows_study_workspace", "workflow.run", "workflows.run"),
    ):
        registry.register(
            RuleDefinition(
                rule_id=rid,
                intent_id=iid,
                locale="multilingual",
                pattern_summary=f"Declarative workflow rule ({tid})",
                supported_aliases=(),
                target_tool_id=tid,
                required_slots=(),
                priority=870,
                specificity=92,
                matcher=_match_workflows,
            )
        )
