"""Phase 08 Part 8.1 read-only Windows UI Automation & screen observation package."""

from niko.vision.browser_view import BrowserObservationService
from niko.vision.diagnostics import collect_vision_diagnostics
from niko.vision.errors import UIA_ERROR_CODES, VisionObservationError
from niko.vision.models import (
    CanonicalControlType,
    ControlState,
    ElementIdentityEvidence,
    ObservationStatus,
    PhysicalBounds,
    PrivacyClassification,
    UIElementObservation,
    WindowObservation,
)
from niko.vision.observer import ScreenObserverService
from niko.vision.ocr import OcrObservationService
from niko.vision.uia import WindowsUiaService
from niko.vision.visual.models import OCRObservation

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
