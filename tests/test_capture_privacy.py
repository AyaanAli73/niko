"""Tests for Part 8.3 visual observation privacy locks & read-only diagnostics."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.health import run_health_check
from jarvis_lite.vision.ocr import OcrObservationService
from jarvis_lite.vision.visual.models import ImageTransform


def test_privacy_defaults_locked() -> None:
    cfg = ConfigurationManager().load().config
    assert cfg.screen.capture.enabled is False
    assert cfg.screen.capture.foreground_only is True
    assert cfg.screen.capture.allow_full_desktop is False
    assert cfg.screen.capture.allow_background_capture is False
    assert cfg.screen.capture.continuous_capture is False
    assert cfg.screen.capture.save_screenshots is False

    assert cfg.screen.ocr.enabled is False
    assert cfg.screen.ocr.automatic_downloads is False
    assert cfg.screen.ocr.use_gpu is False
    assert cfg.screen.ocr.privacy.reject_protected_windows is True
    assert cfg.screen.ocr.privacy.save_processed_images is False
    assert cfg.screen.ocr.privacy.save_raw_ocr_output is False
    assert cfg.screen.ocr.privacy.allow_temporary_image_files is False
    assert cfg.screen.ocr.privacy.allow_cloud_ocr is False
    assert cfg.screen.ocr.privacy.allow_model_direct_observation is False


def test_health_check_includes_visual_ocr_without_capturing() -> None:
    report = run_health_check(config_manager=None)
    ids = {c.identifier: c for c in report.components}
    assert "visual_ocr_observation" in ids
    comp = ids["visual_ocr_observation"]
    assert comp.status == "DISABLED"
    assert comp.implemented is True
    assert comp.verified is True


def test_safe_dict_never_contains_png_bytes_and_shutdown_clears_store() -> None:
    cfg = ConfigurationManager().load().config
    fixture_dir = Path("tests/fixtures/ocr")
    png_bytes = (fixture_dir / "english.png").read_bytes()
    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t10\t10\t50\t20\t92.0\tSubmit\n"
    ).encode("utf-8")

    svc = OcrObservationService(config=cfg, tesseract_runner=lambda *a, **k: (tsv, 1.0))
    obs = svc.recognize_png_bytes(
        png_bytes=png_bytes,
        transform=ImageTransform(
            original_image_width=320,
            original_image_height=120,
            crop_width=320,
            crop_height=120,
            processed_image_width=320,
            processed_image_height=120,
            mapping_verified=True,
        ),
        session_id="priv-sess",
        language="eng",
        preprocess_mode="none",
        tesseract_exe=Path("synthetic.exe"),
        tessdata_dir=fixture_dir,
        skip_asset_check=True,
    )
    safe = obs.to_safe_dict()
    assert "png_bytes" not in safe
    assert svc.store.get_latest_observation("priv-sess") is not None
    svc.shutdown()
    assert svc.store.get_latest_observation("priv-sess") is None
