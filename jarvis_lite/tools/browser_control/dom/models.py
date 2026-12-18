"""Typed data contracts for Part 3.3/3.5 DOM search-result extraction and video selection."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any

from jarvis_lite.tools.browser_control.reliability.models import PageStateClassification


class ResultKind(str, Enum):
    VIDEO = "VIDEO"
    WEB = "WEB"
    CHANNEL = "CHANNEL"
    SPONSORED = "SPONSORED"
    NAV_CHROME = "NAV_CHROME"
    HIDDEN = "HIDDEN"


@dataclass(frozen=True)
class SearchResultCandidate:
    """Normalized visible result candidate extracted cleanly from supported search layouts."""

    index: int | None  # 1-based among eligible candidates, None if excluded
    title: str
    url: str
    url_host: str | None
    kind: ResultKind
    eligible: bool
    is_sponsored: bool
    is_visible: bool
    is_duplicate: bool
    excluded_reason: str | None
    selector_strategy: str

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["kind"] = self.kind.value
        return d


@dataclass(frozen=True)
class DomExtractionResult:
    """Structured result of extracting and filtering visible search candidates."""

    status: str  # SUCCESS, EMPTY, LAYOUT_UNRECOGNIZED, USER_ATTENTION_REQUIRED, FAILED
    page_id: str
    navigation_generation: int
    page_url: str
    page_title: str
    page_state: PageStateClassification
    layout_matched: bool
    selector_strategy: str | None
    eligible_candidates: tuple[SearchResultCandidate, ...]
    excluded_candidates: tuple[SearchResultCandidate, ...]
    error_code: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "page_id": self.page_id,
            "navigation_generation": self.navigation_generation,
            "page_url": self.page_url,
            "page_title": self.page_title,
            "page_state": self.page_state.value,
            "layout_matched": self.layout_matched,
            "selector_strategy": self.selector_strategy,
            "eligible_count": len(self.eligible_candidates),
            "eligible_candidates": [c.to_dict() for c in self.eligible_candidates],
            "excluded_count": len(self.excluded_candidates),
            "excluded_candidates": [c.to_dict() for c in self.excluded_candidates],
            "error_code": self.error_code,
            "message": self.message,
        }


@dataclass(frozen=True)
class VideoResultActionResult:
    """Structured result for browser.open_video_result and browser.play_result."""

    status: str  # SUCCESS, PARTIAL, DRY_RUN, CANCELLED, FAILED, BLOCKED
    operation: str
    destination_verified: bool
    playback_verified: bool
    session_id: str | None
    page_id: str | None
    selected_candidate: SearchResultCandidate | None = None
    destination_url: str | None = None
    destination_title: str | None = None
    http_status: int | None = None
    media_state: dict[str, Any] | None = None
    partial_state: dict[str, Any] | None = None
    error_code: str | None = None
    message: str = ""
    warnings: tuple[str, ...] = ()
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["selected_candidate"] = self.selected_candidate.to_dict() if self.selected_candidate else None
        d["warnings"] = list(self.warnings)
        return d
