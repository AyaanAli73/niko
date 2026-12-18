"""Image dimension, pixel-count, and memory-budget validation before OCR allocation."""

from __future__ import annotations

import struct

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.vision.visual.errors import VisualObservationError

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def read_png_dimensions(png_bytes: bytes) -> tuple[int, int]:
    """Parse PNG IHDR width and height safely using stdlib struct."""
    if not png_bytes or len(png_bytes) < 24 or not png_bytes.startswith(_PNG_SIGNATURE):
        raise VisualObservationError("IMAGE_INVALID", "Input bytes are not a valid PNG image.")
    if png_bytes[12:16] != b"IHDR":
        raise VisualObservationError("IMAGE_INVALID", "PNG missing IHDR header.")
    width, height = struct.unpack(">II", png_bytes[16:24])
    if width <= 0 or height <= 0:
        raise VisualObservationError("IMAGE_INVALID", f"Invalid PNG dimensions {width}x{height}.")
    return int(width), int(height)


def validate_image_budget(
    *,
    png_bytes: bytes,
    config: JarvisConfig,
    is_processed: bool = False,
) -> tuple[int, int, int]:
    """Validate encoded bytes, pixel count, & uncompressed RGB estimate against config budgets."""
    width, height = read_png_dimensions(png_bytes)
    pixels = width * height
    raw_est = pixels * 3
    cap_cfg = config.screen.capture
    pre_cfg = config.screen.ocr.preprocessing

    if len(png_bytes) > pre_cfg.max_encoded_image_bytes:
        raise VisualObservationError(
            "IMAGE_TOO_LARGE",
            f"Encoded PNG ({len(png_bytes)} bytes) exceeds max_encoded_image_bytes ({pre_cfg.max_encoded_image_bytes}).",
        )
    max_px = pre_cfg.max_processed_pixels if is_processed else cap_cfg.max_capture_pixels
    if pixels > max_px:
        raise VisualObservationError(
            "IMAGE_TOO_LARGE",
            f"Image pixel count ({pixels}) exceeds limit ({max_px}).",
        )
    if raw_est > cap_cfg.max_raw_image_bytes:
        raise VisualObservationError(
            "IMAGE_TOO_LARGE",
            f"Estimated raw RGB buffer ({raw_est} bytes) exceeds max_raw_image_bytes ({cap_cfg.max_raw_image_bytes}).",
        )
    return width, height, raw_est
