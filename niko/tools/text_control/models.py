"""Typed contracts and outcomes for Part 4.3 GUI Unicode typing and clipboard preservation."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class GuiTextOutcome(str, Enum):
    TEXT_INSERTION_VERIFIED = "TEXT_INSERTION_VERIFIED"
    TEXT_INPUT_SUBMITTED_UNVERIFIED = "TEXT_INPUT_SUBMITTED_UNVERIFIED"
    TEXT_PARTIALLY_SUBMITTED = "TEXT_PARTIALLY_SUBMITTED"
    TEXT_TARGET_FOCUS_LOST = "TEXT_TARGET_FOCUS_LOST"
    TEXT_INSERTION_CANCELLED = "TEXT_INSERTION_CANCELLED"
    TEXT_INSERTION_FAILED = "TEXT_INSERTION_FAILED"
    DRY_RUN_COMPLETED = "DRY_RUN_COMPLETED"


class GuiTargetClassification(str, Enum):
    ELIGIBLE_PLAIN_EDITOR = "ELIGIBLE_PLAIN_EDITOR"
    ELIGIBLE_MULTILINE_EDITOR = "ELIGIBLE_MULTILINE_EDITOR"
    RESTRICTED_TERMINAL = "RESTRICTED_TERMINAL"
    RESTRICTED_SENSITIVE_FIELD = "RESTRICTED_SENSITIVE_FIELD"
    RESTRICTED_COMMAND_SURFACE = "RESTRICTED_COMMAND_SURFACE"
    UNVERIFIED_CONTROL = "UNVERIFIED_CONTROL"


@dataclass(frozen=True)
class GuiTargetInspection:
    app_id: str
    app_display_name: str
    window_id: str
    native_handle: int
    process_id: int
    window_class: str
    focused_hwnd: int | None
    focused_control_class: str | None
    classification: GuiTargetClassification
    multiline_capable: bool
    has_active_selection: bool
    is_foreground: bool
    safe_message: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["classification"] = self.classification.value
        return data


@dataclass(frozen=True)
class ClipboardSnapshot:
    sequence_number: int
    present_formats: tuple[int, ...]
    preservable: bool
    text_content: str | None = None
    unsupported_reason: str | None = None


@dataclass(frozen=True)
class GuiTypingResult:
    status: str  # OK, WARNING, FAILED, CANCELLED
    outcome: GuiTextOutcome
    target_app: str
    target_window_id: str | None
    method: str  # "unicode_sendinput" | "clipboard_paste" | "dry_run"
    code_points_requested: int
    code_points_submitted: int
    utf16_units_requested: int
    utf16_units_submitted: int
    input_submission_complete: bool
    actual_inserted_text_verified: bool
    document_saved: bool
    clipboard_used: bool
    clipboard_restored: bool | None
    side_effect_possible: bool
    message: str
    error_code: str | None = None
    warnings: tuple[str, ...] = ()
    extra: dict[str, Any] = field(default_factory=dict)

    def to_observed_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "target_app": self.target_app,
            "target_window_id": self.target_window_id,
            "method": self.method,
            "code_points_requested": self.code_points_requested,
            "code_points_submitted": self.code_points_submitted,
            "utf16_units_requested": self.utf16_units_requested,
            "utf16_units_submitted": self.utf16_units_submitted,
            "input_submission_complete": self.input_submission_complete,
            "actual_inserted_text_verified": self.actual_inserted_text_verified,
            "document_saved": self.document_saved,
            "clipboard_used": self.clipboard_used,
            "clipboard_restored": self.clipboard_restored,
            "side_effect_possible": self.side_effect_possible,
            "gui_outcome": self.outcome.value,
        }
        if self.extra:
            payload.update(self.extra)
        return payload

    def to_dict(self) -> dict[str, Any]:
        return self.to_observed_dict()
