"""Synthetic and optional real-Windows screenshot capture smoke test (Part 8.3)."""

from __future__ import annotations

import argparse
import json
import struct
import time
import zlib

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.models import PhysicalBounds
from jarvis_lite.vision.visual.capture_admission import admit_capture_request
from jarvis_lite.vision.visual.capture_backend import (
    PillowScreenCaptureProvider,
    probe_capture_dependencies,
)
from jarvis_lite.vision.visual.errors import VisualObservationError
from jarvis_lite.vision.visual.image_preprocessor import preprocess_image_bytes
from jarvis_lite.vision.visual.image_validation import validate_image_budget
from jarvis_lite.vision.visual.models import ImageTransform
from jarvis_lite.vision.windows.foreground_resolver import (
    ForegroundTargetResolver,
    ResolvedForegroundTarget,
)


def _synthetic_png(width: int = 320, height: int = 120) -> bytes:
    raw = b"".join(b"\x00" + b"\xfa\xfa\xfa" * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class _StubResolver:
    def __init__(self, target: ResolvedForegroundTarget) -> None:
        self._target = target

    def resolve_active(self) -> ResolvedForegroundTarget:
        return self._target


def run_synthetic_smoke() -> dict[str, object]:
    cfg = ConfigurationManager().load().config
    start = time.monotonic()
    target = ResolvedForegroundTarget(
        found=True,
        allowed=True,
        hwnd=101,
        pid=202,
        process_name="notepad.exe",
        title="Untitled - Notepad",
        window_state="NORMAL",
        bounds=PhysicalBounds(left=100, top=100, right=420, bottom=220),
        identity_fingerprint="synthetic-fp-1",
    )
    resolver = _StubResolver(target)
    resolved, auth = admit_capture_request(
        config=cfg,
        foreground_resolver=resolver,  # type: ignore[arg-type]
        session_id="smoke",
        request_id="req-smoke",
        require_enabled=False,
    )
    raw_png = _synthetic_png(320, 120)
    w, h, _ = validate_image_budget(png_bytes=raw_png, config=cfg, is_processed=False)
    tx = ImageTransform(
        source_coordinate_space="physical_screen_pixels",
        capture_origin_x=resolved.bounds.left,
        capture_origin_y=resolved.bounds.top,
        original_image_width=w,
        original_image_height=h,
        crop_width=w,
        crop_height=h,
        processed_image_width=w,
        processed_image_height=h,
        mapping_verified=True,
    )
    processed, final_tx = preprocess_image_bytes(
        png_bytes=raw_png,
        transform=tx,
        config=cfg.screen.ocr.preprocessing,
        mode_override="original",
    )
    elapsed_ms = round((time.monotonic() - start) * 1000.0, 2)
    return {
        "mode": "synthetic",
        "status": "PASSED",
        "target_hwnd": auth.target_hwnd,
        "original_bytes": len(raw_png),
        "processed_bytes": len(processed),
        "mapping_verified": final_tx.mapping_verified,
        "elapsed_ms": elapsed_ms,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Part 8.3 screenshot capture smoke test.")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--real-windows", action="store_true")
    parser.add_argument("--fixture-window", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.real_windows or args.fixture_window:
        cfg = ConfigurationManager().load().config
        deps_ok, note = probe_capture_dependencies()
        if not deps_ok:
            payload = {"mode": "real_windows", "status": "VERIFICATION_PENDING", "error_code": "CAPTURE_UNSUPPORTED", "message": note}
            print(json.dumps(payload, indent=2) if args.json else note)
            return 3
        fg_resolver = ForegroundTargetResolver()
        provider = PillowScreenCaptureProvider(config=cfg, foreground_resolver=fg_resolver)
        try:
            target, auth = admit_capture_request(
                config=cfg,
                foreground_resolver=fg_resolver,
                session_id="smoke",
                request_id="live",
                require_enabled=False,
            )
            frame = provider.capture_approved_window(auth=auth, target=target)
            payload = {"mode": "real_windows", "status": "PASSED", "hwnd": target.hwnd, "width": frame.width, "height": frame.height}
            print(json.dumps(payload, indent=2) if args.json else f"Captured {frame.width}x{frame.height}")
            return 0
        except VisualObservationError as exc:
            payload = {"mode": "real_windows", "status": "FAILED", "error_code": exc.code, "message": exc.message}
            print(json.dumps(payload, indent=2) if args.json else exc.message)
            return 1

    payload = run_synthetic_smoke()
    print(json.dumps(payload, indent=2) if args.json else f"Capture Smoke: {payload['status']} ({payload['elapsed_ms']} ms)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
