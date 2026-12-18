"""Tests for Part 8.3 screenshot capture admission and target-scope enforcement."""

from __future__ import annotations

import pytest

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.models import PhysicalBounds
from jarvis_lite.vision.visual.capture_admission import admit_capture_request
from jarvis_lite.vision.visual.errors import VisualObservationError
from jarvis_lite.vision.windows.foreground_resolver import ResolvedForegroundTarget


class _StubResolver:
    def __init__(self, target: ResolvedForegroundTarget) -> None:
        self._target = target

    def resolve_active(self) -> ResolvedForegroundTarget:
        return self._target


def _make_target(
    *,
    found: bool = True,
    allowed: bool = True,
    window_state: str = "NORMAL",
    bounds: PhysicalBounds | None = PhysicalBounds(left=100, top=100, right=600, bottom=400),
    reason: str = "",
) -> ResolvedForegroundTarget:
    return ResolvedForegroundTarget(
        found=found,
        allowed=allowed,
        hwnd=4242,
        pid=9001,
        process_name="notepad.exe",
        title="Test Window",
        window_state=window_state,
        bounds=bounds,
        identity_fingerprint="fp-4242",
        reason=reason,
    )


def test_capture_disabled_by_default_raises() -> None:
    cfg = ConfigurationManager().load().config
    resolver = _StubResolver(_make_target())
    with pytest.raises(VisualObservationError) as exc_info:
        admit_capture_request(
            config=cfg,
            foreground_resolver=resolver,  # type: ignore[arg-type]
            session_id="s1",
            request_id="r1",
            require_enabled=True,
        )
    assert exc_info.value.code == "CAPTURE_DISABLED"


def test_protected_window_rejected() -> None:
    cfg = ConfigurationManager().load().config
    resolver = _StubResolver(_make_target(allowed=False, reason="Protected password window"))
    with pytest.raises(VisualObservationError) as exc_info:
        admit_capture_request(
            config=cfg,
            foreground_resolver=resolver,  # type: ignore[arg-type]
            session_id="s1",
            request_id="r1",
            require_enabled=False,
        )
    assert exc_info.value.code == "PROTECTED_TARGET"


def test_unverified_bounds_rejected() -> None:
    cfg = ConfigurationManager().load().config
    resolver = _StubResolver(_make_target(bounds=None))
    with pytest.raises(VisualObservationError) as exc_info:
        admit_capture_request(
            config=cfg,
            foreground_resolver=resolver,  # type: ignore[arg-type]
            session_id="s1",
            request_id="r1",
            require_enabled=False,
        )
    assert exc_info.value.code == "CAPTURE_SCOPE_UNVERIFIED"


def test_region_outside_active_window_rejected() -> None:
    cfg = ConfigurationManager().load().config
    resolver = _StubResolver(_make_target())
    outside = PhysicalBounds(left=50, top=120, right=300, bottom=200)
    with pytest.raises(VisualObservationError) as exc_info:
        admit_capture_request(
            config=cfg,
            foreground_resolver=resolver,  # type: ignore[arg-type]
            session_id="s1",
            request_id="r1",
            approved_region=outside,
            require_enabled=False,
        )
    assert exc_info.value.code == "REGION_INVALID"


def test_valid_active_window_and_region_admitted() -> None:
    cfg = ConfigurationManager().load().config
    resolver = _StubResolver(_make_target())
    sub = PhysicalBounds(left=120, top=120, right=320, bottom=220)
    target, auth = admit_capture_request(
        config=cfg,
        foreground_resolver=resolver,  # type: ignore[arg-type]
        session_id="s1",
        request_id="r1",
        approved_region=sub,
        require_enabled=False,
    )
    assert target.hwnd == 4242
    assert auth.approved_capture_scope == "approved_region"
    assert auth.approved_region == sub
