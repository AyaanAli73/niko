"""Canonical typed contracts for ToolDefinition, ToolRequest, VerificationEvidence, and ActionResult."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from jarvis_lite.tools.errors import ToolRequestParseError

MAX_TOOL_REQUEST_BYTES = 16384  # 16 KiB hard cap (Section 33)
MAX_JSON_NESTING_DEPTH = 16
TOOL_SCHEMA_VERSION = 1

_FORBIDDEN_REQUEST_KEYS = frozenset(
    {
        "input_source",
        "permissions",
        "user_authorization",
        "bypass_confirmation",
        "confirm_bypass",
        "skip_confirmation",
        "allow_elevated_execution",
        "privilege",
        "admin",
        "handler",
        "callable",
        "session_override",
        "security_override",
    }
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ToolCategory(str, Enum):
    GENERAL = "GENERAL"
    SYSTEM_INFORMATION = "SYSTEM_INFORMATION"
    APPLICATION = "APPLICATION"
    WINDOW = "WINDOW"
    MOUSE = "MOUSE"
    KEYBOARD = "KEYBOARD"
    AUDIO = "AUDIO"
    DISPLAY = "DISPLAY"
    MEDIA = "MEDIA"
    POWER = "POWER"
    BROWSER = "BROWSER"
    FILES = "FILES"
    TEXT = "TEXT"
    DOCUMENTS = "DOCUMENTS"
    WORKFLOWS = "WORKFLOWS"
    AUTOMATION_CONTROL = "AUTOMATION_CONTROL"
    DIAGNOSTICS = "DIAGNOSTICS"


class ToolRiskLevel(str, Enum):
    READ_ONLY = "READ_ONLY"
    REVERSIBLE = "REVERSIBLE"
    CONTEXT_SENSITIVE = "CONTEXT_SENSITIVE"
    DISRUPTIVE = "DISRUPTIVE"
    RESTRICTED = "RESTRICTED"


class ActionResultStatus(str, Enum):
    OK = "ok"
    FAILED = "failed"
    CANCELLED = "cancelled"
    NEEDS_CONFIRMATION = "needs_confirmation"


class ActionOutcome(str, Enum):
    VERIFIED = "VERIFIED"
    ALREADY_IN_REQUESTED_STATE = "ALREADY_IN_REQUESTED_STATE"
    INPUT_SUBMITTED = "INPUT_SUBMITTED"
    ADJUSTED_VALUE_VERIFIED = "ADJUSTED_VALUE_VERIFIED"
    DRY_RUN_COMPLETED = "DRY_RUN_COMPLETED"
    UNVERIFIED = "UNVERIFIED"
    PARTIALLY_EXECUTED = "PARTIALLY_EXECUTED"
    TIMEOUT = "TIMEOUT"
    TARGET_NOT_FOUND = "TARGET_NOT_FOUND"
    TARGET_AMBIGUOUS = "TARGET_AMBIGUOUS"
    TARGET_CHANGED = "TARGET_CHANGED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    FEATURE_DISABLED = "FEATURE_DISABLED"
    UNSUPPORTED = "UNSUPPORTED"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    CLEANUP_FAILED = "CLEANUP_FAILED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class CleanupState(str, Enum):
    NOT_NEEDED = "NOT_NEEDED"
    COMPLETE = "COMPLETE"
    CLEANUP_FAILED = "CLEANUP_FAILED"


class TrustedInputSource(str, Enum):
    CLI_INTERACTIVE = "CLI_INTERACTIVE"
    CLI_ONESHOT = "CLI_ONESHOT"
    INTERNAL_TEST = "INTERNAL_TEST"
    TRUSTED_APPLICATION_SERVICE = "TRUSTED_APPLICATION_SERVICE"
    VOICE = "VOICE"
    DESKTOP_GUI = "DESKTOP_GUI"
    LOCAL_AI = "LOCAL_AI"
    WORKFLOW = "WORKFLOW"


class ToolSideEffectType(str, Enum):
    NONE = "NONE"
    PROCESS_LAUNCH = "PROCESS_LAUNCH"
    WINDOW_STATE = "WINDOW_STATE"
    WINDOW_CLOSE = "WINDOW_CLOSE"
    DESKTOP_INPUT = "DESKTOP_INPUT"
    SYSTEM_AUDIO = "SYSTEM_AUDIO"
    DISPLAY_BRIGHTNESS = "DISPLAY_BRIGHTNESS"
    MEDIA_PLAYBACK = "MEDIA_PLAYBACK"
    OS_POWER = "OS_POWER"
    BROWSER_SESSION = "BROWSER_SESSION"
    BROWSER_NAVIGATION = "BROWSER_NAVIGATION"
    FILESYSTEM_MUTATION = "FILESYSTEM_MUTATION"
    DOCUMENT_OPEN = "DOCUMENT_OPEN"
    WORKFLOW_ORCHESTRATION = "WORKFLOW_ORCHESTRATION"


@dataclass(frozen=True)
class FieldSchema:
    """Strict scalar/enum argument specification."""

    field_type: str  # "string", "integer", "number", "boolean", "object"
    required: bool = False
    default: Any = None
    description: str = ""
    min_value: float | None = None
    max_value: float | None = None
    min_length: int | None = None
    max_length: int | None = None
    enum_values: tuple[Any, ...] | None = None
    sensitive: bool = False
    nested_properties: tuple[FieldSchemaProperty, ...] = ()

    def to_json_schema(self) -> dict[str, Any]:
        schema: dict[str, Any] = {
            "type": self.field_type,
            "description": self.description,
        }
        if self.min_value is not None:
            schema["minimum"] = self.min_value
        if self.max_value is not None:
            schema["maximum"] = self.max_value
        if self.min_length is not None:
            schema["minLength"] = self.min_length
        if self.max_length is not None:
            schema["maxLength"] = self.max_length
        if self.enum_values is not None:
            schema["enum"] = list(self.enum_values)
        if self.default is not None:
            schema["default"] = self.default
        if self.sensitive:
            schema["x-sensitive"] = True
        if self.field_type == "object" and self.nested_properties:
            props = {p.name: p.schema.to_json_schema() for p in self.nested_properties}
            req = [p.name for p in self.nested_properties if p.schema.required]
            schema["properties"] = props
            schema["required"] = req
            schema["additionalProperties"] = False
        return schema


@dataclass(frozen=True)
class FieldSchemaProperty:
    name: str
    schema: FieldSchema


@dataclass(frozen=True)
class ObjectSchema:
    """Root JSON-schema-compatible argument contract for a registered tool."""

    properties: tuple[FieldSchemaProperty, ...] = ()
    additional_properties: bool = False

    def property_map(self) -> dict[str, FieldSchema]:
        return {p.name: p.schema for p in self.properties}

    def sensitive_fields(self) -> frozenset[str]:
        return frozenset(p.name for p in self.properties if p.schema.sensitive)

    def to_json_schema(self) -> dict[str, Any]:
        props = {p.name: p.schema.to_json_schema() for p in self.properties}
        req = [p.name for p in self.properties if p.schema.required]
        return {
            "type": "object",
            "properties": props,
            "required": req,
            "additionalProperties": self.additional_properties,
        }


@dataclass(frozen=True)
class TimeoutPolicy:
    default_seconds: float
    max_seconds: float
    interruptible: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VerificationPolicy:
    method: str  # e.g. PROCESS_IDENTITY, FOREGROUND_WINDOW, AUDIO_ENDPOINT_READBACK, etc.
    required_postcondition: str
    requires_observed_state: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ConfirmationPolicy:
    always_required: bool = False
    conditional_on: str | None = None
    scope: str = "none"  # "none", "window_close", "high_volume", "power_action"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CapabilityRequirement:
    automation_master_required: bool = False
    config_flag_path: tuple[str, ...] = ()  # e.g. ("audio", "enabled")
    windows_only: bool = True
    requires_pycaw: bool = False
    requires_desktop_input: bool = False
    requires_display_brightness: bool = False
    requires_media_api: bool = False
    requires_playwright: bool = False
    requires_power_permission: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["config_flag_path"] = list(self.config_flag_path)
        return d


@dataclass(frozen=True)
class ResourceRequirements:
    workload: str = "command_processing"  # matches ResourceBudgetManager keys
    requires_exclusive_input: bool = False
    starts_external_process: bool = False
    manages_own_orchestration_lock: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VerificationEvidence:
    verification_method: str
    required_postcondition: str
    observed_postcondition: str
    verified: bool
    observed_at: str = field(default_factory=utc_now_iso)
    limitations: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ToolDefinition:
    """Authoritative contract for every executable JARVIS tool."""

    tool_id: str
    display_name: str
    description: str
    category: ToolCategory
    input_schema: ObjectSchema
    result_schema: dict[str, Any]
    handler: Callable[[ToolRequest, Any], ActionResult]
    risk_level: ToolRiskLevel
    required_permissions: tuple[str, ...]
    required_capabilities: CapabilityRequirement
    timeout_policy: TimeoutPolicy
    verification_policy: VerificationPolicy
    confirmation_policy: ConfirmationPolicy = field(default_factory=ConfirmationPolicy)
    enabled: bool = True
    supports_dry_run: bool = True
    supports_cancellation: bool = True
    side_effect_type: ToolSideEffectType = ToolSideEffectType.NONE
    resource_requirements: ResourceRequirements = field(default_factory=ResourceRequirements)
    legacy_aliases: tuple[str, ...] = ()
    introduced_in_phase: str = "Phase 02"

    def to_descriptor(self, *, compact: bool = False) -> dict[str, Any]:
        if compact:
            return {
                "tool_id": self.tool_id,
                "category": self.category.value,
                "description": self.description,
                "arguments": self.input_schema.to_json_schema(),
                "risk_level": self.risk_level.value,
                "supports_dry_run": self.supports_dry_run,
            }
        return {
            "tool_id": self.tool_id,
            "display_name": self.display_name,
            "description": self.description,
            "category": self.category.value,
            "arguments": self.input_schema.to_json_schema(),
            "result_schema": dict(self.result_schema),
            "risk_level": self.risk_level.value,
            "required_permissions": list(self.required_permissions),
            "required_capabilities": self.required_capabilities.to_dict(),
            "enabled": self.enabled,
            "timeout_policy": self.timeout_policy.to_dict(),
            "verification_policy": self.verification_policy.to_dict(),
            "confirmation_policy": self.confirmation_policy.to_dict(),
            "supports_dry_run": self.supports_dry_run,
            "supports_cancellation": self.supports_cancellation,
            "side_effect_type": self.side_effect_type.value,
            "resource_requirements": self.resource_requirements.to_dict(),
            "legacy_aliases": list(self.legacy_aliases),
            "introduced_in_phase": self.introduced_in_phase,
        }


DEFAULT_ACTION_RESULT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "schema_version": {"type": "integer"},
        "request_id": {"type": "string"},
        "tool_id": {"type": "string"},
        "status": {"type": "string", "enum": [s.value for s in ActionResultStatus]},
        "outcome": {"type": "string", "enum": [o.value for o in ActionOutcome]},
        "safe_message": {"type": "string"},
        "observed_state": {"type": "object"},
        "verification": {"type": "object"},
        "error_code": {"type": ["string", "null"]},
        "duration_ms": {"type": "number"},
        "warnings": {"type": "array"},
        "side_effect_possible": {"type": "boolean"},
        "cleanup_status": {"type": "string", "enum": [c.value for c in CleanupState]},
    },
}


@dataclass(frozen=True)
class ToolRequest:
    """Caller-provided tool invocation request (never carries trusted authorization)."""

    tool_id: str
    arguments: dict[str, Any] = field(default_factory=dict)
    dry_run: bool = False
    requested_timeout_ms: int | None = None
    confirmation_reference: str | None = None
    schema_version: int = TOOL_SCHEMA_VERSION
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "request_id": self.request_id,
            "tool_id": self.tool_id,
            "arguments": dict(self.arguments),
            "dry_run": self.dry_run,
            "requested_timeout_ms": self.requested_timeout_ms,
            "confirmation_reference": self.confirmation_reference,
        }


@dataclass(frozen=True)
class ActionResult:
    """Canonical unified execution result returned by ToolExecutor and tool handlers."""

    tool_id: str
    status: ActionResultStatus
    outcome: ActionOutcome
    safe_message: str
    request_id: str = ""
    schema_version: int = TOOL_SCHEMA_VERSION
    observed_state: dict[str, Any] = field(default_factory=dict)
    verification: dict[str, Any] = field(default_factory=dict)
    evidence: tuple[VerificationEvidence, ...] = ()
    error_code: str | None = None
    duration_ms: float = 0.0
    warnings: list[str] = field(default_factory=list)
    side_effect_possible: bool = False
    cleanup_status: CleanupState = CleanupState.NOT_NEEDED
    confirmation_reference: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "request_id": self.request_id,
            "tool_id": self.tool_id,
            "status": self.status.value,
            "outcome": self.outcome.value,
            "safe_message": self.safe_message,
            "observed_state": dict(self.observed_state),
            "verification": dict(self.verification),
            "evidence": [e.to_dict() for e in self.evidence],
            "error_code": self.error_code,
            "duration_ms": self.duration_ms,
            "warnings": list(self.warnings),
            "side_effect_possible": self.side_effect_possible,
            "cleanup_status": self.cleanup_status.value,
            "confirmation_reference": self.confirmation_reference,
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)


def _check_nesting_depth(obj: Any, *, max_depth: int = MAX_JSON_NESTING_DEPTH, _depth: int = 0) -> None:
    if _depth > max_depth:
        raise ToolRequestParseError(
            f"JSON request nesting depth exceeds maximum limit ({max_depth}).",
            "REQUEST_TOO_LARGE",
        )
    if isinstance(obj, dict):
        for v in obj.values():
            _check_nesting_depth(v, max_depth=max_depth, _depth=_depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            _check_nesting_depth(v, max_depth=max_depth, _depth=_depth + 1)


def _strict_object_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ToolRequestParseError(
                f"Duplicate JSON key '{k}' is forbidden.",
                "INVALID_REQUEST",
            )
        out[k] = v
    return out


def _reject_nonfinite_constant(val: str) -> Any:
    raise ToolRequestParseError(
        f"Non-finite numeric literal '{val}' is forbidden in JSON tool requests.",
        "INVALID_ARGUMENT",
    )


def parse_tool_request_json(
    raw_json: str,
    *,
    max_bytes: int = MAX_TOOL_REQUEST_BYTES,
    max_depth: int = MAX_JSON_NESTING_DEPTH,
) -> ToolRequest:
    """Strictly parse untrusted JSON into a safe ToolRequest without eval/pickle/privilege injection."""
    if not isinstance(raw_json, str):
        raise ToolRequestParseError("Tool request JSON must be a string.", "INVALID_REQUEST")
    if len(raw_json.encode("utf-8")) > max_bytes:
        raise ToolRequestParseError(
            f"Tool request payload exceeds {max_bytes} byte limit.",
            "REQUEST_TOO_LARGE",
        )
    try:
        parsed = json.loads(
            raw_json,
            object_pairs_hook=_strict_object_pairs_hook,
            parse_constant=_reject_nonfinite_constant,
        )
    except ToolRequestParseError:
        raise
    except (json.JSONDecodeError, ValueError) as exc:
        raise ToolRequestParseError(f"Invalid JSON syntax: {exc}", "INVALID_REQUEST") from exc

    if not isinstance(parsed, dict):
        raise ToolRequestParseError("Tool request root JSON value must be an object.", "INVALID_REQUEST")

    _check_nesting_depth(parsed, max_depth=max_depth)

    for key in parsed:
        if key.lower() in _FORBIDDEN_REQUEST_KEYS:
            raise ToolRequestParseError(
                f"Untrusted request field '{key}' cannot supply privilege, source, or security overrides.",
                "PERMISSION_DENIED",
            )

    allowed_top = {
        "schema_version",
        "request_id",
        "tool_id",
        "arguments",
        "dry_run",
        "requested_timeout_ms",
        "confirmation_reference",
    }
    for key in parsed:
        if key not in allowed_top:
            raise ToolRequestParseError(
                f"Unexpected top-level request field '{key}'.",
                "INVALID_REQUEST",
            )

    sv = parsed.get("schema_version", TOOL_SCHEMA_VERSION)
    if isinstance(sv, bool) or not isinstance(sv, int) or sv != TOOL_SCHEMA_VERSION:
        raise ToolRequestParseError(
            f"Unsupported schema_version '{sv}'; expected {TOOL_SCHEMA_VERSION}.",
            "INVALID_SCHEMA",
        )

    tool_id = parsed.get("tool_id")
    if not isinstance(tool_id, str) or not tool_id.strip():
        raise ToolRequestParseError("Missing or invalid 'tool_id' string.", "INVALID_REQUEST")

    arguments = parsed.get("arguments", {})
    if not isinstance(arguments, dict):
        raise ToolRequestParseError("'arguments' must be a JSON object.", "INVALID_SCHEMA")

    for arg_key in arguments:
        if not isinstance(arg_key, str) or arg_key.lower() in _FORBIDDEN_REQUEST_KEYS:
            raise ToolRequestParseError(
                f"Disallowed argument name '{arg_key}'.",
                "PERMISSION_DENIED",
            )

    dry_run = parsed.get("dry_run", False)
    if not isinstance(dry_run, bool):
        raise ToolRequestParseError("'dry_run' must be a boolean.", "INVALID_ARGUMENT")

    req_timeout = parsed.get("requested_timeout_ms")
    if req_timeout is not None and (isinstance(req_timeout, bool) or not isinstance(req_timeout, int) or req_timeout <= 0):
        raise ToolRequestParseError("'requested_timeout_ms' must be a positive integer.", "INVALID_ARGUMENT")

    conf_ref = parsed.get("confirmation_reference")
    if conf_ref is not None and not isinstance(conf_ref, str):
        raise ToolRequestParseError("'confirmation_reference' must be a string.", "INVALID_ARGUMENT")

    # Never trust caller-supplied forged/blank request IDs blindly; normalize UUID if omitted
    raw_rid = parsed.get("request_id")
    if raw_rid is not None and (not isinstance(raw_rid, str) or not raw_rid.strip() or len(raw_rid) > 128):
        raise ToolRequestParseError("'request_id' must be a non-empty string (<=128 chars).", "INVALID_REQUEST")
    rid = raw_rid.strip() if isinstance(raw_rid, str) else str(uuid.uuid4())

    return ToolRequest(
        schema_version=sv,
        request_id=rid,
        tool_id=tool_id.strip(),
        arguments=dict(arguments),
        dry_run=dry_run,
        requested_timeout_ms=req_timeout,
        confirmation_reference=conf_ref,
    )
