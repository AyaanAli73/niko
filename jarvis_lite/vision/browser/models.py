"""Typed data contracts for Part 8.2 managed browser DOM observation."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from jarvis_lite.vision.models import ObservationStatus, PrivacyClassification


class BrowserControlRole(str, Enum):
    HEADING = "HEADING"
    BUTTON = "BUTTON"
    LINK = "LINK"
    TEXTBOX = "TEXTBOX"
    SEARCHBOX = "SEARCHBOX"
    CHECKBOX = "CHECKBOX"
    RADIO = "RADIO"
    COMBOBOX = "COMBOBOX"
    TAB = "TAB"
    MENU_ITEM = "MENU_ITEM"
    LIST_ITEM = "LIST_ITEM"
    ARTICLE = "ARTICLE"
    MAIN_REGION = "MAIN_REGION"
    NAVIGATION_REGION = "NAVIGATION_REGION"
    DIALOG = "DIALOG"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class ViewportBounds:
    x: float
    y: float
    width: float
    height: float
    viewport_width: int = 0
    viewport_height: int = 0
    intersects_viewport: bool = False
    coordinate_space: str = "viewport_css_pixels"
    observed_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    def is_valid(self) -> bool:
        return (
            all(math.isfinite(float(v)) for v in (self.x, self.y, self.width, self.height))
            and self.width > 0.0
            and self.height > 0.0
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SemanticLocatorDescriptor:
    locator_kind: str  # role_name | test_id | dom_id | text | search_result
    role: str
    safe_accessible_name: str = ""
    exact_match: bool = True
    approved_test_id: str = ""
    approved_dom_id: str = ""
    ancestor_scope: str = ""
    frame_scope: str = "main"
    ambiguous: bool = False
    match_count: int = 1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BrowserElementIdentity:
    trusted_session_id: str
    browser_session_id: str
    page_id: str
    navigation_generation: int
    document_identity: str
    observation_id: str
    dom_node_token: str = ""
    role: str = ""
    safe_name: str = ""
    expires_at: str = ""


@dataclass(frozen=True)
class BrowserElementObservation:
    element_reference: str
    role: BrowserControlRole
    safe_name: str
    name_source: str
    safe_identifier: str
    locator_descriptor: SemanticLocatorDescriptor
    frame_reference: str = "main"
    viewport_bounds: ViewportBounds | None = None
    visibility_assessment: str = "unknown"
    enabled_state: bool | None = None
    readonly_state: bool | None = None
    checked_state: bool | None = None
    expanded_state: bool | None = None
    selected_state: bool | None = None
    heading_level: int | None = None
    safe_href: str = ""
    privacy_classification: PrivacyClassification = PrivacyClassification.PUBLIC_CHROME
    reference_eligible: bool = True
    observed_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    identity_evidence: BrowserElementIdentity | None = None

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "element_reference": self.element_reference,
            "role": self.role.value,
            "safe_name": self.safe_name,
            "name_source": self.name_source,
            "safe_identifier": self.safe_identifier,
            "locator_descriptor": self.locator_descriptor.to_dict(),
            "frame_reference": self.frame_reference,
            "viewport_bounds": self.viewport_bounds.to_dict() if self.viewport_bounds else None,
            "visibility_assessment": self.visibility_assessment,
            "enabled_state": self.enabled_state,
            "readonly_state": self.readonly_state,
            "checked_state": self.checked_state,
            "expanded_state": self.expanded_state,
            "selected_state": self.selected_state,
            "heading_level": self.heading_level,
            "safe_href": self.safe_href,
            "privacy_classification": self.privacy_classification.value,
            "reference_eligible": self.reference_eligible,
            "observed_at": self.observed_at,
        }


@dataclass(frozen=True)
class BrowserObservation:
    observation_id: str
    session_id: str
    request_id: str
    source_backend: str = "browser_dom"
    status: ObservationStatus = ObservationStatus.OBSERVED
    managed_browser_session_id: str = ""
    page_id: str = ""
    navigation_generation: int = 0
    document_identity: str = ""
    safe_title: str = ""
    sanitized_url: str = ""
    origin: str = ""
    viewport_width: int = 0
    viewport_height: int = 0
    foreground_state: str = "unknown"
    observed_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    expires_at: str = ""
    elements: tuple[BrowserElementObservation, ...] = ()
    search_results: tuple[dict[str, Any], ...] = ()
    visited_node_count: int = 0
    retained_element_count: int = 0
    redacted_element_count: int = 0
    complete: bool = False
    truncation_reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    error_code: str | None = None
    error_message: str = ""

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "observation_id": self.observation_id,
            "session_id": self.session_id,
            "request_id": self.request_id,
            "source_backend": self.source_backend,
            "status": self.status.value,
            "managed_browser_session_id": self.managed_browser_session_id,
            "page_id": self.page_id,
            "navigation_generation": self.navigation_generation,
            "document_identity": self.document_identity,
            "safe_title": self.safe_title,
            "sanitized_url": self.sanitized_url,
            "origin": self.origin,
            "viewport_width": self.viewport_width,
            "viewport_height": self.viewport_height,
            "foreground_state": self.foreground_state,
            "observed_at": self.observed_at,
            "expires_at": self.expires_at,
            "elements": [el.to_safe_dict() for el in self.elements],
            "search_results": list(self.search_results),
            "visited_node_count": self.visited_node_count,
            "retained_element_count": self.retained_element_count,
            "redacted_element_count": self.redacted_element_count,
            "complete": self.complete,
            "truncation_reasons": list(self.truncation_reasons),
            "warnings": list(self.warnings),
            "error_code": self.error_code,
            "error_message": self.error_message,
        }
