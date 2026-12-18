"""Typed immutable contracts for Part 8.3 capture, coordinate transforms, & Tesseract OCR."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from jarvis_lite.vision.models import ObservationStatus, PhysicalBounds, PrivacyClassification


class OCRConfidenceCategory(str, Enum):
    HIGH = "HIGH"        # >= 85
    REVIEW = "REVIEW"    # 60 .. < 85
    LOW = "LOW"          # < 60
    UNKNOWN = "UNKNOWN"


def classify_ocr_confidence(score: float | None) -> OCRConfidenceCategory:
    if score is None or score < 0.0:
        return OCRConfidenceCategory.UNKNOWN
    if score >= 85.0:
        return OCRConfidenceCategory.HIGH
    if score >= 60.0:
        return OCRConfidenceCategory.REVIEW
    return OCRConfidenceCategory.LOW


@dataclass(frozen=True)
class ImageTransform:
    source_coordinate_space: str = "physical_screen_pixels"
    capture_origin_x: int = 0
    capture_origin_y: int = 0
    original_image_width: int = 0
    original_image_height: int = 0
    crop_left: int = 0
    crop_top: int = 0
    crop_width: int = 0
    crop_height: int = 0
    scale_x: float = 1.0
    scale_y: float = 1.0
    padding_left: int = 0
    padding_top: int = 0
    processed_image_width: int = 0
    processed_image_height: int = 0
    mapping_verified: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CaptureAuthorization:
    session_id: str
    request_id: str
    target_hwnd: int
    target_pid: int
    target_identity_fingerprint: str
    approved_capture_scope: str  # active_window | approved_region
    approved_region: PhysicalBounds | None = None
    configuration_generation: int = 1
    expires_at: str = ""


@dataclass(frozen=True)
class CapturedImageFrame:
    capture_id: str
    png_bytes: bytes = field(repr=False)
    width: int = 0
    height: int = 0
    channels: int = 3
    raw_byte_estimate: int = 0
    transform: ImageTransform = field(default_factory=ImageTransform)
    captured_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )


@dataclass(frozen=True)
class OCRWord:
    word_reference: str
    raw_recognized_text: str
    safe_display_text: str
    engine_confidence: float | None
    confidence_category: OCRConfidenceCategory
    block_number: int
    paragraph_number: int
    line_number: int
    word_number: int
    processed_image_bounds: PhysicalBounds
    original_image_bounds: PhysicalBounds
    physical_screen_bounds: PhysicalBounds | None
    screen_mapping_verified: bool
    quality_flags: tuple[str, ...] = ()
    privacy_classification: PrivacyClassification = PrivacyClassification.PUBLIC_CHROME
    reference_eligible: bool = True

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "word_reference": self.word_reference,
            "safe_display_text": self.safe_display_text,
            "engine_confidence": self.engine_confidence,
            "confidence_category": self.confidence_category.value,
            "block_number": self.block_number,
            "paragraph_number": self.paragraph_number,
            "line_number": self.line_number,
            "word_number": self.word_number,
            "processed_image_bounds": self.processed_image_bounds.to_dict(),
            "original_image_bounds": self.original_image_bounds.to_dict(),
            "physical_screen_bounds": self.physical_screen_bounds.to_dict() if self.physical_screen_bounds else None,
            "screen_mapping_verified": self.screen_mapping_verified,
            "quality_flags": list(self.quality_flags),
            "privacy_classification": self.privacy_classification.value,
            "reference_eligible": self.reference_eligible,
        }


@dataclass(frozen=True)
class OCRLine:
    line_reference: str
    ordered_word_references: tuple[str, ...]
    safe_recognized_text: str
    image_bounds: PhysicalBounds
    confidence_summary: float | None
    quality_flags: tuple[str, ...] = ()

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "line_reference": self.line_reference,
            "ordered_word_references": list(self.ordered_word_references),
            "safe_recognized_text": self.safe_recognized_text,
            "image_bounds": self.image_bounds.to_dict(),
            "confidence_summary": self.confidence_summary,
            "quality_flags": list(self.quality_flags),
        }


@dataclass(frozen=True)
class OCRObservation:
    observation_id: str
    request_id: str
    session_id: str
    capture_id: str = ""
    target_hwnd: int = 0
    target_pid: int = 0
    target_identity_fingerprint: str = ""
    source_backend: str = "tesseract_ocr"
    language_mode: str = "eng+hin"
    engine_version: str = ""
    image_transform: ImageTransform | None = None
    observed_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    expires_at: str = ""
    words: tuple[OCRWord, ...] = ()
    lines: tuple[OCRLine, ...] = ()
    word_count: int = 0
    line_count: int = 0
    complete: bool = False
    truncation_reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    status: ObservationStatus = ObservationStatus.OBSERVED
    error_code: str | None = None
    error_message: str = ""

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "observation_id": self.observation_id,
            "request_id": self.request_id,
            "session_id": self.session_id,
            "capture_id": self.capture_id,
            "target_hwnd": self.target_hwnd,
            "target_pid": self.target_pid,
            "target_identity_fingerprint": self.target_identity_fingerprint,
            "source_backend": self.source_backend,
            "language_mode": self.language_mode,
            "engine_version": self.engine_version,
            "image_transform": self.image_transform.to_dict() if self.image_transform else None,
            "observed_at": self.observed_at,
            "expires_at": self.expires_at,
            "words": [w.to_safe_dict() for w in self.words],
            "lines": [ln.to_safe_dict() for ln in self.lines],
            "word_count": self.word_count,
            "line_count": self.line_count,
            "complete": self.complete,
            "truncation_reasons": list(self.truncation_reasons),
            "warnings": list(self.warnings),
            "status": self.status.value,
            "error_code": self.error_code,
            "error_message": self.error_message,
        }
