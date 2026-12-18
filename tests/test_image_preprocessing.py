"""Tests for Part 8.3 PNG budget validation and lightweight image preprocessing."""

from __future__ import annotations

import struct
import zlib

import pytest

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.visual.errors import VisualObservationError
from jarvis_lite.vision.visual.image_preprocessor import preprocess_image_bytes
from jarvis_lite.vision.visual.image_validation import read_png_dimensions, validate_image_budget
from jarvis_lite.vision.visual.models import ImageTransform


def _make_png(width: int, height: int) -> bytes:
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def test_read_png_dimensions_and_budget_valid() -> None:
    cfg = ConfigurationManager().load().config
    png = _make_png(200, 100)
    w, h = read_png_dimensions(png)
    assert (w, h) == (200, 100)
    bw, bh, raw_est = validate_image_budget(png_bytes=png, config=cfg, is_processed=False)
    assert (bw, bh, raw_est) == (200, 100, 60000)


def test_invalid_png_rejected() -> None:
    cfg = ConfigurationManager().load().config
    with pytest.raises(VisualObservationError) as exc_info:
        validate_image_budget(png_bytes=b"NOT_A_PNG", config=cfg)
    assert exc_info.value.code == "IMAGE_INVALID"


def test_oversized_raw_bytes_rejected() -> None:
    cfg = ConfigurationManager().load().config
    huge = _make_png(10, 10) + (b"0" * (cfg.screen.ocr.preprocessing.max_encoded_image_bytes + 1))
    with pytest.raises(VisualObservationError) as exc_info:
        validate_image_budget(png_bytes=huge, config=cfg, is_processed=False)
    assert exc_info.value.code == "IMAGE_TOO_LARGE"


def test_preprocess_original_preserves_transform() -> None:
    cfg = ConfigurationManager().load().config
    png = _make_png(160, 80)
    tx = ImageTransform(
        original_image_width=160,
        original_image_height=80,
        crop_width=160,
        crop_height=80,
        processed_image_width=160,
        processed_image_height=80,
        mapping_verified=True,
    )
    out_bytes, out_tx = preprocess_image_bytes(
        png_bytes=png,
        transform=tx,
        config=cfg.screen.ocr.preprocessing,
        mode_override="original",
    )
    assert out_bytes == png
    assert out_tx.processed_image_width == 160
    assert out_tx.processed_image_height == 80
    assert out_tx.scale_x == 1.0
