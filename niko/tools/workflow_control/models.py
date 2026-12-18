"""Typed declarative workflow definitions, compiled plans, state machines, receipts, and undo contracts."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class WorkflowCategory(str, Enum):
    DEVELOPMENT = "DEVELOPMENT"
    PRODUCTIVITY = "PRODUCTIVITY"
    STUDY = "STUDY"
    DOCUMENTS = "DOCUMENTS"
    SYSTEM = "SYSTEM"
    CUSTOM = "CUSTOM"


class WorkflowParameterType(str, Enum):
    STRING = "string"
    INTEGER = "integer"
    BOOLEAN = "boolean"
    ENUM = "enum"
    APPROVED_ROOT_ID = "approved_root_id"
    SAFE_FILENAME = "safe_filename"
    SAFE_FOLDER_NAME = "safe_folder_name"
    DOCUMENT_REFERENCE = "document_reference"


class WorkflowFailurePolicy(str, Enum):
    STOP = "STOP"
    CONTINUE_OPTIONAL_ONLY = "CONTINUE_OPTIONAL_ONLY"
    PAUSE_FOR_USER = "PAUSE_FOR_USER"
    RETURN_PARTIAL = "RETURN_PARTIAL"


class WorkflowStatus(str, Enum):
    CREATED = "CREATED"
    VALIDATING = "VALIDATING"
    PREFLIGHT = "PREFLIGHT"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    READY = "READY"
    RUNNING = "RUNNING"
    PAUSED_FOR_USER = "PAUSED_FOR_USER"
    COMPLETED = "COMPLETED"
    COMPLETED_WITH_WARNINGS = "COMPLETED_WITH_WARNINGS"
    PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMED_OUT = "TIMED_OUT"
    EXPIRED = "EXPIRED"


class StepStatus(str, Enum):
    PENDING = "PENDING"
    VALIDATING = "VALIDATING"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    RUNNING = "RUNNING"
    VERIFIED = "VERIFIED"
    COMPLETED_UNVERIFIED = "COMPLETED_UNVERIFIED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"
    BLOCKED = "BLOCKED"


class UndoEligibilityCategory(str, Enum):
    NO_UNDO_REQUIRED = "NO_UNDO_REQUIRED"
    REVERSIBLE_WITH_VALIDATION = "REVERSIBLE_WITH_VALIDATION"
    MANUAL_RECOVERY_AVAILABLE = "MANUAL_RECOVERY_AVAILABLE"
    UNSUPPORTED = "UNSUPPORTED"
    UNSAFE_TARGET_CHANGED = "UNSAFE_TARGET_CHANGED"
    IRREVERSIBLE = "IRREVERSIBLE"


@dataclass(frozen=True)
class WorkflowParameter:
    name: str
    value_type: WorkflowParameterType
    required: bool = False
    default: Any = None
    description: str = ""
    minimum: int | float | None = None
    maximum: int | float | None = None
    allowed_values: tuple[Any, ...] = ()
    max_length: int | None = None
    validator_id: str | None = None
    prompt_text: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": self.value_type.value,
            "required": self.required,
            "default": self.default,
            "description": self.description,
            "minimum": self.minimum,
            "maximum": self.maximum,
            "allowed_values": list(self.allowed_values) if self.allowed_values else None,
            "max_length": self.max_length,
            "validator_id": self.validator_id,
            "prompt_text": self.prompt_text,
        }


@dataclass(frozen=True)
class WorkflowStepDefinition:
    step_id: str
    display_name: str
    tool_id: str
    arguments: dict[str, Any] = field(default_factory=dict)
    depends_on: tuple[str, ...] = ()
    when: dict[str, Any] | None = None
    required: bool = True
    timeout_seconds: float = 10.0
    accepted_outcomes: tuple[str, ...] = ("VERIFIED",)
    verification_required: bool = True
    failure_policy: WorkflowFailurePolicy = WorkflowFailurePolicy.STOP
    output_bindings: tuple[str, ...] = ()
    requires_app: str | None = None
    requires_source_extensions: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "display_name": self.display_name,
            "tool_id": self.tool_id,
            "arguments": dict(self.arguments),
            "depends_on": list(self.depends_on),
            "when": dict(self.when) if self.when else None,
            "required": self.required,
            "timeout_seconds": self.timeout_seconds,
            "accepted_outcomes": list(self.accepted_outcomes),
            "verification_required": self.verification_required,
            "failure_policy": self.failure_policy.value,
            "output_bindings": list(self.output_bindings),
            "requires_app": self.requires_app,
            "requires_source_extensions": self.requires_source_extensions,
        }


@dataclass(frozen=True)
class WorkflowDefinition:
    schema_version: int
    workflow_id: str
    version: int
    display_name: str
    description: str
    aliases: tuple[str, ...]
    category: WorkflowCategory
    parameters: dict[str, WorkflowParameter]
    steps: tuple[WorkflowStepDefinition, ...]
    risk_level: str = "REVERSIBLE"
    default_timeout_seconds: int = 60
    confirmation_policy: dict[str, Any] = field(default_factory=lambda: {"required_for_mutations": True, "always_required": False})
    failure_policy: WorkflowFailurePolicy = WorkflowFailurePolicy.STOP
    enabled: bool = True
    source: str = "builtin"
    definition_hash: str = ""
    introduced_in_phase: str = "Phase 04 (Part 4.5)"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "workflow_id": self.workflow_id,
            "version": self.version,
            "display_name": self.display_name,
            "description": self.description,
            "aliases": list(self.aliases),
            "category": self.category.value,
            "parameters": {k: v.to_dict() for k, v in self.parameters.items()},
            "steps": [s.to_dict() for s in self.steps],
            "risk_level": self.risk_level,
            "default_timeout_seconds": self.default_timeout_seconds,
            "confirmation_policy": dict(self.confirmation_policy),
            "failure_policy": self.failure_policy.value,
            "enabled": self.enabled,
            "source": self.source,
            "definition_hash": self.definition_hash,
            "introduced_in_phase": self.introduced_in_phase,
        }


@dataclass(frozen=True)
class CompiledStep:
    step_id: str
    display_name: str
    tool_id: str
    depends_on: tuple[str, ...]
    required: bool
    active: bool
    skip_reason: str | None
    resolved_static_arguments: dict[str, Any]
    unresolved_output_refs: dict[str, tuple[str, str]]
    symbolic_target_summary: dict[str, Any]
    timeout_seconds: float
    accepted_outcomes: tuple[str, ...]
    verification_required: bool
    failure_policy: WorkflowFailurePolicy
    requires_runtime_parent_verification: bool = False
    requires_app: str | None = None
    requires_source_extensions: bool = False

    def to_dict(self) -> dict[str, Any]:
        # Omit large starter template literal content from public plan dict while showing character count
        safe_args: dict[str, Any] = {}
        for k, v in self.resolved_static_arguments.items():
            if k == "text" and isinstance(v, str) and len(v) > 120:
                safe_args[k] = f"<reviewed-template:{len(v)}-chars>"
            else:
                safe_args[k] = v
        return {
            "step_id": self.step_id,
            "display_name": self.display_name,
            "tool_id": self.tool_id,
            "depends_on": list(self.depends_on),
            "required": self.required,
            "active": self.active,
            "skip_reason": self.skip_reason,
            "resolved_static_arguments": safe_args,
            "unresolved_output_refs": {k: {"step": v[0], "field": v[1]} for k, v in self.unresolved_output_refs.items()},
            "symbolic_target_summary": dict(self.symbolic_target_summary),
            "timeout_seconds": self.timeout_seconds,
            "accepted_outcomes": list(self.accepted_outcomes),
            "verification_required": self.verification_required,
            "failure_policy": self.failure_policy.value,
            "requires_runtime_parent_verification": self.requires_runtime_parent_verification,
        }


@dataclass(frozen=True)
class PreflightIssue:
    category: str  # tool, permission, application, filesystem, collision, resource, dependency
    step_id: str | None
    error_code: str
    message: str
    blocking: bool = True
    remediation: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PreflightReport:
    passed: bool
    issues: tuple[PreflightIssue, ...]
    missing_permissions: tuple[str, ...]
    missing_applications: tuple[str, ...]
    collisions_detected: tuple[str, ...]
    symbolic_future_paths: tuple[str, ...]
    planned_side_effects: tuple[str, ...]
    confirmation_required: bool
    confirmation_reason: str | None
    resource_decision: str = "APPROVED"
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "issues": [i.to_dict() for i in self.issues],
            "missing_permissions": list(self.missing_permissions),
            "missing_applications": list(self.missing_applications),
            "collisions_detected": list(self.collisions_detected),
            "symbolic_future_paths": list(self.symbolic_future_paths),
            "planned_side_effects": list(self.planned_side_effects),
            "confirmation_required": self.confirmation_required,
            "confirmation_reason": self.confirmation_reason,
            "resource_decision": self.resource_decision,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class CompiledWorkflowPlan:
    plan_id: str
    plan_hash: str
    workflow_id: str
    workflow_version: int
    definition_hash: str
    parameter_hash: str
    session_id: str
    validated_parameters: dict[str, Any]
    resolved_steps: tuple[CompiledStep, ...]
    required_permissions: tuple[str, ...]
    required_confirmations: tuple[str, ...]
    resource_requirements: dict[str, Any]
    planned_side_effects: tuple[str, ...]
    unresolved_output_bindings: tuple[str, ...]
    timeout_seconds: float
    created_at_utc: str
    created_at_monotonic: float
    expires_at_monotonic: float

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "plan_hash": self.plan_hash,
            "workflow_id": self.workflow_id,
            "workflow_version": self.workflow_version,
            "definition_hash": self.definition_hash,
            "parameter_hash": self.parameter_hash,
            "session_id": self.session_id,
            "resolved_steps": [s.to_dict() for s in self.resolved_steps],
            "required_permissions": list(self.required_permissions),
            "required_confirmations": list(self.required_confirmations),
            "resource_requirements": dict(self.resource_requirements),
            "planned_side_effects": list(self.planned_side_effects),
            "unresolved_output_bindings": list(self.unresolved_output_bindings),
            "timeout_seconds": self.timeout_seconds,
            "created_at_utc": self.created_at_utc,
        }


@dataclass(frozen=True)
class StepExecutionReceipt:
    step_id: str
    display_name: str
    tool_id: str
    status: StepStatus
    started_at_utc: str
    completed_at_utc: str
    duration_ms: float
    verified: bool
    outcome: str
    error_code: str | None = None
    underlying_error_code: str | None = None
    side_effect_possible: bool = False
    safe_message: str = ""
    observed_state: dict[str, Any] = field(default_factory=dict)
    verification_evidence: list[dict[str, Any]] = field(default_factory=list)
    confirmation_reference: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "display_name": self.display_name,
            "tool_id": self.tool_id,
            "status": self.status.value,
            "started_at_utc": self.started_at_utc,
            "completed_at_utc": self.completed_at_utc,
            "duration_ms": self.duration_ms,
            "verified": self.verified,
            "outcome": self.outcome,
            "error_code": self.error_code,
            "underlying_error_code": self.underlying_error_code,
            "side_effect_possible": self.side_effect_possible,
            "safe_message": self.safe_message,
            "observed_state": dict(self.observed_state),
            "verification_evidence": list(self.verification_evidence),
            "confirmation_reference": self.confirmation_reference,
        }


@dataclass(frozen=True)
class RecoveryOption:
    option_id: str
    kind: str  # "resume", "manual_cleanup", "manual_restore", "manual_close", "retry_explicit"
    description: str
    target_step_id: str | None = None
    executable_tool_id: str | None = None
    requires_confirmation: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class UndoOption:
    undo_id: str
    step_id: str
    tool_id: str
    category: UndoEligibilityCategory
    description: str
    executable: bool = False
    compensation_tool_id: str | None = None
    compensation_arguments: dict[str, Any] = field(default_factory=dict)
    expected_target_identity: dict[str, Any] | None = None
    expected_parent_identity: dict[str, Any] | None = None
    backup_reference: dict[str, Any] | None = None
    requires_confirmation: bool = True
    conflict_reason: str | None = None
    required_permissions: tuple[str, ...] = ()

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "undo_id": self.undo_id,
            "step_id": self.step_id,
            "tool_id": self.tool_id,
            "category": self.category.value,
            "description": self.description,
            "executable": self.executable,
            "compensation_tool_id": self.compensation_tool_id,
            "requires_confirmation": self.requires_confirmation,
            "conflict_reason": self.conflict_reason,
            "required_permissions": list(self.required_permissions),
            "backup_reference": dict(self.backup_reference) if self.backup_reference else None,
        }


@dataclass(frozen=True)
class WorkflowExecutionReceipt:
    run_id: str
    workflow_id: str
    workflow_version: int
    plan_id: str
    plan_hash: str
    definition_hash: str
    parameter_hash: str
    session_id: str
    status: WorkflowStatus
    started_at_utc: str
    completed_at_utc: str
    duration_ms: float
    total_steps: int
    verified_steps: int
    failed_steps: int
    skipped_steps: int
    cancelled_steps: int
    step_receipts: tuple[StepExecutionReceipt, ...]
    completed_side_effects: tuple[str, ...]
    unresolved_side_effects: tuple[str, ...]
    failure_reason: str | None
    error_code: str | None
    pending_step_id: str | None
    confirmation_reference: str | None
    recovery_options: tuple[RecoveryOption, ...]
    undo_options: tuple[UndoOption, ...]
    warnings: tuple[str, ...] = ()
    automatic_rollback_performed: bool = False

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "workflow_id": self.workflow_id,
            "workflow_version": self.workflow_version,
            "plan_id": self.plan_id,
            "plan_hash": self.plan_hash,
            "session_id": self.session_id,
            "status": self.status.value,
            "started_at_utc": self.started_at_utc,
            "completed_at_utc": self.completed_at_utc,
            "duration_ms": self.duration_ms,
            "total_steps": self.total_steps,
            "verified_steps": self.verified_steps,
            "failed_steps": self.failed_steps,
            "skipped_steps": self.skipped_steps,
            "cancelled_steps": self.cancelled_steps,
            "steps": [s.to_dict() for s in self.step_receipts],
            "completed_side_effects": list(self.completed_side_effects),
            "unresolved_side_effects": list(self.unresolved_side_effects),
            "failure_reason": self.failure_reason,
            "error_code": self.error_code,
            "pending_step_id": self.pending_step_id,
            "confirmation_reference": self.confirmation_reference,
            "recovery_options": [r.to_dict() for r in self.recovery_options],
            "undo_options": [u.to_public_dict() for u in self.undo_options],
            "warnings": list(self.warnings),
            "automatic_rollback_performed": self.automatic_rollback_performed,
        }


@dataclass
class WorkflowConfirmationChallenge:
    confirmation_id: str
    session_id: str
    workflow_id: str
    workflow_version: int
    plan_id: str
    plan_hash: str
    parameter_hash: str
    scope: str  # "workflow_plan" or "step_action"
    target_step_id: str | None
    summary_lines: tuple[str, ...]
    created_monotonic: float
    expires_monotonic: float
    consumed: bool = False
    rejected: bool = False


@dataclass(frozen=True)
class UndoExecutionResult:
    undo_receipt_id: str
    originating_run_id: str
    undo_id: str
    step_id: str
    status: str  # VERIFIED, FAILED, REFUSED, NEEDS_CONFIRMATION
    compensation_tool_id: str | None
    verified: bool
    message: str
    error_code: str | None = None
    observed_state: dict[str, Any] = field(default_factory=dict)
    completed_at_utc: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PendingParameterPrompt:
    prompt_id: str
    session_id: str
    workflow_id: str
    missing_parameter: str
    partial_parameters: dict[str, Any]
    prompt_message: str
    expires_at_monotonic: float
