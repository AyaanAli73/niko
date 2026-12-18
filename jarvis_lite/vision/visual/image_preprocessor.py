"""Lightweight bounded image preprocessing preserving exact ImageTransform geometry."""

from __future__ import annotations

import importlib.util
from dataclasses import replace
from io import BytesIO

from jarvis_lite.config.schema import ScreenOcrPreprocessingConfig
from jarvis_lite.vision.visual.errors import VisualObservationError
from jarvis_lite.vision.visual.models import ImageTransform


def preprocess_image_bytes(
    *,
    png_bytes: bytes,
    transform: ImageTransform,
    config: ScreenOcrPreprocessingConfig,
    mode_override: str = "",
) -> tuple[bytes, ImageTransform]:
    """Apply bounded preprocessing ('original' without PIL, or grayscale/contrast/upscale/threshold)."""
    mode = (mode_override or config.mode or "original").strip().lower()
    if mode == "original":
        return png_bytes, transform

    if importlib.util.find_spec("PIL") is None:
        # Gracefully fall back to original PNG bytes when optional Pillow is not installed
        return png_bytes, transform

    from PIL import Image, ImageOps

    with Image.open(BytesIO(png_bytes)) as img:
        orig_w, orig_h = img.size
        work = img.convert("L") if mode in {"grayscale", "contrast", "upscale", "threshold"} else img.copy()

        scale_x = 1.0
        scale_y = 1.0
        if mode == "contrast":
            work = ImageOps.autocontrast(work, cutoff=1)
        elif mode == "upscale" and config.allow_upscale:
            factor = min(float(config.max_scale_factor), 2.0)
            if factor > 1.0:
                new_w = int(round(orig_w * factor))
                new_h = int(round(orig_h * factor))
                if new_w * new_h <= config.max_processed_pixels:
                    work = work.resize((new_w, new_h), Image.Resampling.BICUBIC)
                    scale_x = float(new_w) / float(orig_w)
                    scale_y = float(new_h) / float(orig_h)
        elif mode == "threshold":
            work = work.point(lambda p: 255 if p > 140 else 0, mode="1").convert("L")

        out_w, out_h = work.size
        if out_w * out_h > config.max_processed_pixels:
            raise VisualObservationError("IMAGE_TOO_LARGE", "Preprocessed image exceeds max_processed_pixels.")

        buf = BytesIO()
        work.save(buf, format="PNG")
        out_bytes = buf.getvalue()
        if len(out_bytes) > config.max_encoded_image_bytes:
            raise VisualObservationError("IMAGE_TOO_LARGE", "Preprocessed PNG exceeds max_encoded_image_bytes.")

        new_tf = replace(
            transform,
            scale_x=scale_x,
            scale_y=scale_y,
            processed_image_width=out_w,
            processed_image_height=out_h,
        )
        return out_bytes, new_tf
