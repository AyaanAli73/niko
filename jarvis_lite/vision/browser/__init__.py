"""Part 8.2 managed browser DOM observation helpers."""

from jarvis_lite.vision.browser.bounds_validator import validate_viewport_bounds
from jarvis_lite.vision.browser.dom_reader import (
    BOUNDED_DOM_EXTRACT_JS,
    build_elements_from_raw,
    compute_document_identity,
)
from jarvis_lite.vision.browser.models import (
    BrowserControlRole,
    BrowserElementIdentity,
    BrowserElementObservation,
    BrowserObservation,
    SemanticLocatorDescriptor,
    ViewportBounds,
)
from jarvis_lite.vision.browser.reference_store import BrowserReferenceStore
from jarvis_lite.vision.browser.semantic_locator import check_locator_match_and_token
from jarvis_lite.vision.browser.sensitive_classifier import (
    classify_web_element_privacy,
    sanitize_web_text,
)
from jarvis_lite.vision.browser.url_sanitizer import (
    is_restricted_browser_url,
    sanitize_browser_url,
)

__all__ = [
    "BOUNDED_DOM_EXTRACT_JS",
    "BrowserControlRole",
    "BrowserElementIdentity",
    "BrowserElementObservation",
    "BrowserObservation",
    "BrowserReferenceStore",
    "SemanticLocatorDescriptor",
    "ViewportBounds",
    "build_elements_from_raw",
    "check_locator_match_and_token",
    "classify_web_element_privacy",
    "compute_document_identity",
    "is_restricted_browser_url",
    "sanitize_browser_url",
    "sanitize_web_text",
    "validate_viewport_bounds",
]
