"""Window, browser URL/doc, control-state, and OCR-assisted verifiers (Part 8.5)."""

from __future__ import annotations

from typing import Any

from jarvis_lite.vision.models import ObservationStatus
from jarvis_lite.vision.verification.models import (
    ExpectationKind,
    ExpectedState,
    VerificationEvidenceRecord,
)
from jarvis_lite.vision.verification.state_comparator import compare_expected_state


def verify_window_state(
    *,
    expectation: ExpectedState,
    window_info: Any,
    expected_hwnd: int = 0,
    expected_pid: int = 0,
    expected_creation_time: str = "",
) -> VerificationEvidenceRecord:
    """Verify native window identity, foreground status, or closed state (never title alone)."""
    if window_info is None or not getattr(window_info, "found", True):
        obs_val: Any = False if expectation.expectation_kind == ExpectationKind.WINDOW_CLOSED else None
        return compare_expected_state(
            expectation=expectation,
            observed_value=obs_val,
            observed_property="window_present",
        )

    hwnd = int(getattr(window_info, "hwnd", 0))
    pid = int(getattr(window_info, "pid", 0))
    ctime = str(getattr(window_info, "process_creation_time", "") or "")
    id_status = "VERIFIED"
    if expected_hwnd and hwnd != expected_hwnd:
        id_status = "MISMATCH"
    if expected_pid and pid != expected_pid:
        id_status = "MISMATCH"
    if expected_creation_time and ctime and ctime != expected_creation_time:
        id_status = "MISMATCH"

    kind = expectation.expectation_kind
    if kind == ExpectationKind.WINDOW_PRESENT:
        val = True
    elif kind == ExpectationKind.WINDOW_CLOSED:
        val = False
    elif kind == ExpectationKind.WINDOW_FOREGROUND:
        val = bool(getattr(window_info, "is_foreground", True))
    elif kind == ExpectationKind.WINDOW_STATE_CHANGED:
        val = str(getattr(window_info, "window_state", "UNKNOWN"))
    else:
        val = None

    return compare_expected_state(
        expectation=expectation,
        observed_value=val,
        observed_property=kind.value,
        identity_status=id_status,
    )


def verify_browser_state(
    *,
    expectation: ExpectedState,
    browser_observation: Any,
    expected_page_id: str = "",
) -> VerificationEvidenceRecord:
    """Verify managed browser URL, document identity, or DOM control state."""
    if browser_observation is None:
        return compare_expected_state(expectation=expectation, observed_value=None)
    if getattr(browser_observation, "status", None) != ObservationStatus.OBSERVED:
        return compare_expected_state(
            expectation=expectation,
            observed_value=None,
            observation_id=str(getattr(browser_observation, "observation_id", "")),
        )

    page_id = str(getattr(browser_observation, "page_id", ""))
    id_status = "VERIFIED"
    if expected_page_id and page_id != expected_page_id:
        id_status = "MISMATCH"

    kind = expectation.expectation_kind
    if kind == ExpectationKind.PAGE_URL_MATCHES:
        val: Any = str(getattr(browser_observation, "sanitized_url", ""))
    elif kind == ExpectationKind.PAGE_DOCUMENT_CHANGED:
        val = str(getattr(browser_observation, "document_identity", ""))
    else:
        val = None

    return compare_expected_state(
        expectation=expectation,
        observed_value=val,
        observation_id=str(getattr(browser_observation, "observation_id", "")),
        observed_property=kind.value,
        identity_status=id_status,
    )


def verify_control_state(
    *,
    expectation: ExpectedState,
    element: Any,
    observation_id: str = "",
) -> VerificationEvidenceRecord:
    """Verify read-only accessible control state from UIA or browser DOM."""
    kind = expectation.expectation_kind
    if element is None:
        val: Any = False if kind == ExpectationKind.CONTROL_REMOVED else None
        return compare_expected_state(
            expectation=expectation,
            observed_value=val,
            observation_id=observation_id,
            observed_property=kind.value,
        )

    state = getattr(element, "state", None)
    if kind == ExpectationKind.CONTROL_PRESENT:
        val = True
    elif kind == ExpectationKind.CONTROL_REMOVED:
        val = False
    elif kind in {ExpectationKind.CONTROL_ENABLED, ExpectationKind.CONTROL_DISABLED}:
        val = getattr(state, "enabled", getattr(element, "enabled", None))
    elif kind == ExpectationKind.CONTROL_CHECKED:
        val = getattr(element, "checked", getattr(state, "checked", None))
    elif kind == ExpectationKind.CONTROL_SELECTED:
        val = getattr(element, "selected", getattr(state, "selected", None))
    elif kind == ExpectationKind.CONTROL_EXPANDED:
        val = getattr(element, "expanded", getattr(state, "expanded", None))
    elif kind == ExpectationKind.SAFE_LABEL_CHANGED:
        val = getattr(element, "safe_name", getattr(element, "safe_label", None))
    else:
        val = None

    return compare_expected_state(
        expectation=expectation,
        observed_value=val,
        observation_id=observation_id,
        observed_property=kind.value,
    )
