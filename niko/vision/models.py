"""Typed read-only screen observation, control, geometry, and identity contracts (Part 8.1)."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class ObservationStatus(str, Enum):
    OBSERVED = "OBSERVED"
    PARTIALLY_OBSERVED = "PARTIALLY_OBSERVED"
    NO_FOREGROUND_WINDOW = "NO_FOREGROUND_WINDOW"
    OBSERVATION_DISABLED = "OBSERVATION_DISABLED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    PROTECTED_TARGET = "PROTECTED_TARGET"
    TARGET_CHANGED = "TARGET_CHANGED"
    TARGET_UNAVAILABLE = "TARGET_UNAVAILABLE"
    UIA_UNAVAILABLE = "UIA_UNAVAILABLE"
    PROVIDER_UNRESPONSIVE = "PROVIDER_UNRESPONSIVE"
    ELEMENT_NOT_AVAILABLE = "ELEMENT_NOT_AVAILABLE"
    REFERENCE_EXPIRED = "REFERENCE_EXPIRED"
    REFERENCE_AMBIGUOUS = "REFERENCE_AMBIGUOUS"
    RESOURCE_BLOCKED = "RESOURCE_BLOCKED"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"
    CLEANUP_UNVERIFIED = "CLEANUP_UNVERIFIED"
    FAILED = "FAILED"


class CanonicalControlType(str, Enum):
    WINDOW = "WINDOW"
    PANE = "PANE"
    BUTTON = "BUTTON"
    EDIT = "EDIT"
    TEXT = "TEXT"
    DOCUMENT = "DOCUMENT"
    MENU = "MENU"
    MENU_BAR = "MENU_BAR"
    MENU_ITEM = "MENU_ITEM"
    TAB = "TAB"
    TAB_ITEM = "TAB_ITEM"
    CHECK_BOX = "CHECK_BOX"
    RADIO_BUTTON = "RADIO_BUTTON"
    COMBO_BOX = "COMBO_BOX"
    LIST = "LIST"
    LIST_ITEM = "LIST_ITEM"
    TREE = "TREE"
    TREE_ITEM = "TREE_ITEM"
    TOOL_BAR = "TOOL_BAR"
    HYPERLINK = "HYPERLINK"
    SLIDER = "SLIDER"
    SCROLL_BAR = "SCROLL_BAR"
    CUSTOM = "CUSTOM"
    UNKNOWN = "UNKNOWN"


class PrivacyClassification(str, Enum):
    PUBLIC_CHROME = "PUBLIC_CHROME"
    RESTRICTED_TEXT_REDACTED = "RESTRICTED_TEXT_REDACTED"
    SENSITIVE_PASSWORD_OMITTED = "SENSITIVE_PASSWORD_OMITTED"
    PROTECTED_BRANCH_OMITTED = "PROTECTED_BRANCH_OMITTED"


@dataclass(frozen=True)
class PhysicalBounds:
    left: int
    top: int
    right: int
    bottom: int
    coordinate_space: str = "physical_screen_pixels"

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    def is_valid(self) -> bool:
        return (
            all(math.isfinite(float(v)) for v in (self.left, self.top, self.right, self.bottom))
            and self.right > self.left
            and self.bottom > self.top
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "left": self.left,
            "top": self.top,
            "right": self.right,
            "bottom": self.bottom,
            "width": self.width,
            "height": self.height,
            "coordinate_space": self.coordinate_space,
        }


@dataclass(frozen=True)
class ControlState:
    enabled: bool | None = None
    offscreen: bool | None = None
    keyboard_focusable: bool | None = None
    has_keyboard_focus: bool | None = None
    bounds_valid: bool = False
    visibility_assessment: str = "unknown"
    state_observed_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ElementIdentityEvidence:
    session_id: str
    observation_id: str
    target_hwnd: int
    target_pid: int
    target_process_creation_time: str
    opaque_runtime_id: tuple[int, ...] = ()
    automation_id: str = ""
    control_type: str = CanonicalControlType.UNKNOWN.value
    provider_pid: int | None = None
    snapshot_generation: int = 1
    observed_at: str = ""
    expires_at: str = ""


@dataclass(frozen=True)
class UIElementObservation:
    element_reference: str
    parent_reference: str | None
    control_type: CanonicalControlType
    native_control_type_id: int | None
    safe_name: str
    automation_id: str
    framework_id: str
    class_name: str
    physical_bounds: PhysicalBounds | None
    state: ControlState
    privacy_classification: PrivacyClassification
    reference_eligible: bool
    depth: int
    observed_at: str
    identity_evidence: ElementIdentityEvidence | None = None
    warnings: tuple[str, ...] = ()

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "element_reference": self.element_reference,
            "parent_reference": self.parent_reference,
            "control_type": self.control_type.value,
            "native_control_type_id": self.native_control_type_id,
            "safe_name": self.safe_name,
            "automation_id": self.automation_id,
            "framework_id": self.framework_id,
            "class_name": self.class_name,
            "physical_bounds": self.physical_bounds.to_dict() if self.physical_bounds else None,
            "state": self.state.to_dict(),
            "privacy_classification": self.privacy_classification.value,
            "reference_eligible": self.reference_eligible,
            "depth": self.depth,
            "observed_at": self.observed_at,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class WindowObservation:
    observation_id: str
    request_id: str
    session_id: str
    source_backend: str
    status: ObservationStatus
    target_hwnd: int = 0
    target_pid: int = 0
    target_process_creation_time: str = ""
    application_id: str = ""
    window_class: str = ""
    safe_window_title: str = ""
    target_identity_fingerprint: str = ""
    window_bounds: PhysicalBounds | None = None
    monitor_id: str = ""
    observed_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    expires_at: str = ""
    coordinate_space: str = "physical_screen_pixels"
    root_element_reference: str | None = None
    elements: tuple[UIElementObservation, ...] = ()
    visited_element_count: int = 0
    retained_element_count: int = 0
    redacted_element_count: int = 0
    property_call_count: int = 0
    maximum_observed_depth: int = 0
    complete: bool = False
    truncation_reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    error_code: str | None = None
    error_message: str = ""

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "observation_id": self.observation_id,
            "request_id": self.request_id,
            "session_id": self.session_id,
            "source_backend": self.source_backend,
            "status": self.status.value,
            "target_hwnd": self.target_hwnd,
            "target_pid": self.target_pid,
            "application_id": self.application_id,
            "window_class": self.window_class,
            "safe_window_title": self.safe_window_title,
            "target_identity_fingerprint": self.target_identity_fingerprint,
            "window_bounds": self.window_bounds.to_dict() if self.window_bounds else None,
            "monitor_id": self.monitor_id,
            "observed_at": self.observed_at,
            "expires_at": self.expires_at,
            "coordinate_space": self.coordinate_space,
            "root_element_reference": self.root_element_reference,
            "elements": [el.to_safe_dict() for el in self.elements],
            "visited_element_count": self.visited_element_count,
            "retained_element_count": self.retained_element_count,
            "redacted_element_count": self.redacted_element_count,
            "property_call_count": self.property_call_count,
            "maximum_observed_depth": self.maximum_observed_depth,
            "complete": self.complete,
            "truncation_reasons": list(self.truncation_reasons),
            "warnings": list(self.warnings),
            "error_code": self.error_code,
            "error_message": self.error_message,
        }
