"""Phase 08 Part 8.1 read-only Windows UI Automation & screen observation package."""

from jarvis_lite.vision.browser_view import BrowserObservationService
from jarvis_lite.vision.diagnostics import collect_vision_diagnostics
from jarvis_lite.vision.errors import UIA_ERROR_CODES, VisionObservationError
from jarvis_lite.vision.models import (
    CanonicalControlType,
    ControlState,
    ElementIdentityEvidence,
    ObservationStatus,
    PhysicalBounds,
    PrivacyClassification,
    UIElementObservation,
    WindowObservation,
)
from jarvis_lite.vision.observer import ScreenObserverService
from jarvis_lite.vision.ocr import OcrObservationService
from jarvis_lite.vision.uia import WindowsUiaService
from jarvis_lite.vision.visual.models import OCRObservation

__all__ = [
    "BrowserObservationService",
    "CanonicalControlType",
    "ControlState",
    "ElementIdentityEvidence",
    "OCRObservation",
    "ObservationStatus",
    "OcrObservationService",
    "PhysicalBounds",
    "PrivacyClassification",
    "ScreenObserverService",
    "UIA_ERROR_CODES",
    "UIElementObservation",
    "VisionObservationError",
    "WindowObservation",
    "WindowsUiaService",
    "collect_vision_diagnostics",
]
