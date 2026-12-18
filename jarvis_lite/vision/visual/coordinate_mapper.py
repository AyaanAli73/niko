"""DPI-aware coordinate transform mapping processed OCR boxes back to image & screen pixels."""

from __future__ import annotations

from jarvis_lite.vision.models import PhysicalBounds
from jarvis_lite.vision.visual.models import ImageTransform


def transform_processed_box_to_original(
    *,
    left: int,
    top: int,
    width: int,
    height: int,
    transform: ImageTransform,
) -> PhysicalBounds:
    """Invert padding, scaling, and crop offsets to recover original captured image bounds."""
    sx = transform.scale_x if transform.scale_x > 0.0 else 1.0
    sy = transform.scale_y if transform.scale_y > 0.0 else 1.0

    ox1 = transform.crop_left + (float(left - transform.padding_left) / sx)
    oy1 = transform.crop_top + (float(top - transform.padding_top) / sy)
    ox2 = ox1 + (float(width) / sx)
    oy2 = oy1 + (float(height) / sy)

    return PhysicalBounds(
        left=int(round(ox1)),
        top=int(round(oy1)),
        right=max(int(round(ox1)) + 1, int(round(ox2))),
        bottom=max(int(round(oy1)) + 1, int(round(oy2))),
        coordinate_space="captured_image_pixels",
    )


def transform_processed_box_to_screen(
    *,
    left: int,
    top: int,
    width: int,
    height: int,
    transform: ImageTransform,
) -> PhysicalBounds | None:
    """Map processed OCR bounds to physical screen pixels ONLY when mapping_verified is True."""
    if not transform.mapping_verified or transform.source_coordinate_space != "physical_screen_pixels":
        return None
    orig = transform_processed_box_to_original(
        left=left,
        top=top,
        width=width,
        height=height,
        transform=transform,
    )
    sx1 = transform.capture_origin_x + orig.left
    sy1 = transform.capture_origin_y + orig.top
    sx2 = transform.capture_origin_x + orig.right
    sy2 = transform.capture_origin_y + orig.bottom
    return PhysicalBounds(
        left=sx1,
        top=sy1,
        right=sx2,
        bottom=sy2,
        coordinate_space="physical_screen_pixels",
    )
