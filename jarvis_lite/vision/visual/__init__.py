"""Visual screenshot capture, preprocessing, coordinate mapping, and Tesseract OCR."""

from jarvis_lite.vision.visual.capture_admission import admit_capture_request
from jarvis_lite.vision.visual.capture_backend import (
    PillowScreenCaptureProvider,
    ScreenCaptureProvider,
    probe_capture_dependencies,
)
from jarvis_lite.vision.visual.coordinate_mapper import (
    transform_processed_box_to_original,
    transform_processed_box_to_screen,
)
from jarvis_lite.vision.visual.errors import OCR_ERROR_CODES, VisualObservationError
from jarvis_lite.vision.visual.image_preprocessor import preprocess_image_bytes
from jarvis_lite.vision.visual.image_validation import read_png_dimensions, validate_image_budget
from jarvis_lite.vision.visual.models import (
    CaptureAuthorization,
    CapturedImageFrame,
    ImageTransform,
    OCRConfidenceCategory,
    OCRLine,
    OCRObservation,
    OCRWord,
    classify_ocr_confidence,
)
from jarvis_lite.vision.visual.tesseract_assets import (
    ALLOWED_OCR_LANGUAGES,
    probe_tesseract_runtime,
    resolve_tessdata_dir,
    resolve_tesseract_executable,
    validate_language_mode,
    verify_tessdata_assets,
)
from jarvis_lite.vision.visual.tesseract_runner import run_tesseract_tsv
from jarvis_lite.vision.visual.tsv_parser import parse_tesseract_tsv
from jarvis_lite.vision.visual.visual_references import OcrReferenceEntry, OcrReferenceStore

__all__ = [
    "ALLOWED_OCR_LANGUAGES",
    "CaptureAuthorization",
    "CapturedImageFrame",
    "ImageTransform",
    "OCRConfidenceCategory",
    "OCRLine",
    "OCRObservation",
    "OCRWord",
    "OCR_ERROR_CODES",
    "OcrReferenceEntry",
    "OcrReferenceStore",
    "PillowScreenCaptureProvider",
    "ScreenCaptureProvider",
    "VisualObservationError",
    "admit_capture_request",
    "classify_ocr_confidence",
    "parse_tesseract_tsv",
    "preprocess_image_bytes",
    "probe_capture_dependencies",
    "probe_tesseract_runtime",
    "read_png_dimensions",
    "resolve_tessdata_dir",
    "resolve_tesseract_executable",
    "run_tesseract_tsv",
    "transform_processed_box_to_original",
    "transform_processed_box_to_screen",
    "validate_image_budget",
    "validate_language_mode",
    "verify_tessdata_assets",
]
