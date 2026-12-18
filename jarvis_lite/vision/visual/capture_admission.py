"""Strict capture admission & region containment checks (never broadens to full desktop)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.vision.models import PhysicalBounds
from jarvis_lite.vision.visual.errors import VisualObservationError
from jarvis_lite.vision.visual.models import CaptureAuthorization
from jarvis_lite.vision.windows.foreground_resolver import (
    ForegroundTargetResolver,
    ResolvedForegroundTarget,
)


def admit_capture_request(
    *,
    config: JarvisConfig,
    foreground_resolver: ForegroundTargetResolver,
    session_id: str,
    request_id: str,
    approved_region: PhysicalBounds | None = None,
    require_enabled: bool = True,
) -> tuple[ResolvedForegroundTarget, CaptureAuthorization]:
    """Validate config, foreground window identity, privacy, & strict region containment."""
    scr = config.screen
    cap = scr.capture
    if require_enabled and (not scr.enabled or not cap.enabled):
        raise VisualObservationError(
            "CAPTURE_DISABLED",
            "Screen capture is disabled ([screen].enabled and [screen.capture].enabled must be true).",
        )
    if cap.allow_full_desktop:
        raise VisualObservationError("CAPTURE_PERMISSION_DENIED", "Full-desktop capture is forbidden.")

    target = foreground_resolver.resolve_active()
    if not target.found:
        raise VisualObservationError("WINDOW_NOT_VISIBLE", target.reason or "No foreground window available.")
    if not target.allowed:
        raise VisualObservationError("PROTECTED_TARGET", target.reason or "Protected target cannot be captured.")
    if target.window_state in {"MINIMIZED", "HIDDEN", "CLOSED"}:
        raise VisualObservationError("WINDOW_NOT_VISIBLE", f"Window state '{target.window_state}' cannot be captured.")
    if target.bounds is None or not target.bounds.is_valid():
        raise VisualObservationError("CAPTURE_SCOPE_UNVERIFIED", "Foreground window physical bounds unavailable.")

    scope = "active_window"
    if approved_region is not None:
        if not approved_region.is_valid():
            raise VisualObservationError("REGION_INVALID", "Approved region has invalid or empty bounds.")
        wb = target.bounds
        if (
            approved_region.left < wb.left
            or approved_region.top < wb.top
            or approved_region.right > wb.right
            or approved_region.bottom > wb.bottom
        ):
            raise VisualObservationError(
                "REGION_INVALID",
                "Approved region extends outside the verified foreground window bounds.",
            )
        scope = "approved_region"

    exp = (datetime.now(timezone.utc) + timedelta(seconds=int(config.screen.ocr.observation_ttl_seconds))).isoformat(
        timespec="seconds"
    )
    auth = CaptureAuthorization(
        session_id=session_id,
        request_id=request_id,
        target_hwnd=target.hwnd,
        target_pid=target.pid,
        target_identity_fingerprint=target.identity_fingerprint,
        approved_capture_scope=scope,
        approved_region=approved_region,
        expires_at=exp,
    )
    return target, auth
