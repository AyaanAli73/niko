"""Authorized HWND-scoped screenshot capture provider (never full desktop)."""

from __future__ import annotations

import importlib.util
import uuid
from io import BytesIO
from typing import Protocol

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.vision.visual.errors import VisualObservationError
from jarvis_lite.vision.visual.image_validation import validate_image_budget
from jarvis_lite.vision.visual.models import (
    CaptureAuthorization,
    CapturedImageFrame,
    ImageTransform,
)
from jarvis_lite.vision.windows.foreground_resolver import (
    ForegroundTargetResolver,
    ResolvedForegroundTarget,
)


def probe_capture_dependencies() -> tuple[bool, str]:
    """Check if Pillow with ImageGrab is installed without triggering capture."""
    if importlib.util.find_spec("PIL") is None:
        return False, "Optional Pillow (pillow==13.0.0) not installed."
    try:
        from PIL import ImageGrab  # noqa: F401
        from PIL import __version__ as pil_ver

        return True, f"Pillow {pil_ver} ImageGrab available."
    except Exception as exc:  # noqa: BLE001
        return False, f"Pillow ImageGrab probe failed: {exc}"


class ScreenCaptureProvider(Protocol):
    def inspect_capabilities(self) -> dict[str, object]: ...
    def capture_approved_window(self, *, auth: CaptureAuthorization, target: ResolvedForegroundTarget) -> CapturedImageFrame: ...
    def shutdown(self) -> None: ...


class PillowScreenCaptureProvider:
    """Memory-only active-window capture via Pillow ImageGrab.grab(window=hwnd)."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        foreground_resolver: ForegroundTargetResolver | None = None,
    ) -> None:
        self._config = config
        self._fg = foreground_resolver or ForegroundTargetResolver()

    def inspect_capabilities(self) -> dict[str, object]:
        ok, note = probe_capture_dependencies()
        return {
            "backend": "pillow",
            "available": ok,
            "note": note,
            "full_desktop_allowed": False,
        }

    def capture_approved_window(
        self,
        *,
        auth: CaptureAuthorization,
        target: ResolvedForegroundTarget,
    ) -> CapturedImageFrame:
        ok, note = probe_capture_dependencies()
        if not ok:
            raise VisualObservationError("CAPTURE_UNSUPPORTED", note)

        from PIL import ImageGrab

        try:
            img = ImageGrab.grab(window=int(auth.target_hwnd))
        except TypeError as exc:
            raise VisualObservationError(
                "CAPTURE_UNSUPPORTED",
                f"Installed Pillow ImageGrab does not support window=hwnd isolation: {exc}",
            ) from exc
        except Exception as exc:  # noqa: BLE001
            raise VisualObservationError("CAPTURE_SCOPE_UNVERIFIED", f"Window capture failed: {exc}") from exc

        try:
            if not self._fg.verify_unchanged(target):
                raise VisualObservationError(
                    "TARGET_CHANGED",
                    "Foreground target changed or moved during screenshot acquisition; frame discarded.",
                )

            if auth.approved_capture_scope == "approved_region" and auth.approved_region is not None and target.bounds is not None:
                wb = target.bounds
                reg = auth.approved_region
                crop_box = (
                    max(0, reg.left - wb.left),
                    max(0, reg.top - wb.top),
                    max(1, reg.right - wb.left),
                    max(1, reg.bottom - wb.top),
                )
                work_img = img.crop(crop_box)
                origin_x, origin_y = reg.left, reg.top
            else:
                work_img = img
                origin_x = target.bounds.left if target.bounds else 0
                origin_y = target.bounds.top if target.bounds else 0

            buf = BytesIO()
            work_img.save(buf, format="PNG")
            png_bytes = buf.getvalue()
        finally:
            img.close()

        w, h, raw_est = validate_image_budget(png_bytes=png_bytes, config=self._config, is_processed=False)
        tf = ImageTransform(
            source_coordinate_space="physical_screen_pixels",
            capture_origin_x=origin_x,
            capture_origin_y=origin_y,
            original_image_width=w,
            original_image_height=h,
            crop_left=0,
            crop_top=0,
            crop_width=w,
            crop_height=h,
            scale_x=1.0,
            scale_y=1.0,
            padding_left=0,
            padding_top=0,
            processed_image_width=w,
            processed_image_height=h,
            mapping_verified=(target.bounds is not None),
        )
        return CapturedImageFrame(
            capture_id=f"cap_{uuid.uuid4().hex[:10]}",
            png_bytes=png_bytes,
            width=w,
            height=h,
            raw_byte_estimate=raw_est,
            transform=tf,
        )

    def shutdown(self) -> None:
        pass
