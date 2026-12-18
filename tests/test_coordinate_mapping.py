"""Tests for Part 8.3 DPI-aware coordinate mapping across processed/original/screen spaces."""

from __future__ import annotations

from jarvis_lite.vision.visual.coordinate_mapper import (
    transform_processed_box_to_original,
    transform_processed_box_to_screen,
)
from jarvis_lite.vision.visual.models import ImageTransform


def test_coordinate_mapping_with_crop_scale_and_padding() -> None:
    tx = ImageTransform(
        source_coordinate_space="physical_screen_pixels",
        capture_origin_x=500,
        capture_origin_y=300,
        original_image_width=800,
        original_image_height=600,
        crop_left=40,
        crop_top=20,
        crop_width=400,
        crop_height=200,
        scale_x=2.0,
        scale_y=2.0,
        padding_left=10,
        padding_top=10,
        processed_image_width=820,
        processed_image_height=420,
        mapping_verified=True,
    )
    # Processed box at (50, 30) size (100, 40)
    # Unpadded: (40, 20) -> unscaled: (20, 10) size (50, 20) -> + crop(40, 20) = (60, 30) .. (110, 50)
    orig = transform_processed_box_to_original(
        left=50,
        top=30,
        width=100,
        height=40,
        transform=tx,
    )
    assert (orig.left, orig.top, orig.right, orig.bottom) == (60, 30, 110, 50)

    scr = transform_processed_box_to_screen(
        left=50,
        top=30,
        width=100,
        height=40,
        transform=tx,
    )
    assert scr is not None
    assert (scr.left, scr.top, scr.right, scr.bottom) == (560, 330, 610, 350)


def test_unverified_mapping_returns_none_for_screen_bounds() -> None:
    tx = ImageTransform(
        original_image_width=200,
        original_image_height=100,
        processed_image_width=200,
        processed_image_height=100,
        mapping_verified=False,
    )
    orig = transform_processed_box_to_original(
        left=10,
        top=10,
        width=40,
        height=20,
        transform=tx,
    )
    assert (orig.left, orig.top, orig.right, orig.bottom) == (10, 10, 50, 30)
    assert (
        transform_processed_box_to_screen(
            left=10,
            top=10,
            width=40,
            height=20,
            transform=tx,
        )
        is None
    )
