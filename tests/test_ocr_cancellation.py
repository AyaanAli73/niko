"""Tests for Part 8.3 OCR cancellation, timeout, and read-only ToolRegistry integration."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.contracts import ToolRiskLevel
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.vision.models import ObservationStatus
from jarvis_lite.vision.ocr import OcrObservationService
from jarvis_lite.vision.visual.models import ImageTransform


def test_cancel_event_stops_ocr_before_execution() -> None:
    cfg = ConfigurationManager().load().config
    fixture_dir = Path("tests/fixtures/ocr")
    png_bytes = (fixture_dir / "english.png").read_bytes()
    cancel = threading.Event()
    cancel.set()

    svc = OcrObservationService(config=cfg)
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
        session_id="cancel-sess",
        language="eng",
        preprocess_mode="none",
        cancel_event=cancel,
        tesseract_exe=Path(sys.executable),
        tessdata_dir=fixture_dir,
        skip_asset_check=True,
    )
    assert obs.status == ObservationStatus.FAILED
    assert obs.error_code == "CANCELLED"


def test_vision_ocr_tools_registered_read_only() -> None:
    registry = ToolRegistry()
    register_builtin_tools(registry, finalize=True)
    expected = {
        "vision.ocr_status",
        "vision.ocr_inspect_active_window",
        "vision.ocr_inspect_approved_region",
        "vision.ocr_list_words",
        "vision.ocr_list_lines",
        "vision.ocr_inspect_reference",
        "vision.ocr_clear_observation",
    }
    for tool_id in expected:
        assert registry.contains(tool_id), f"Missing tool {tool_id}"
        defn = registry.get(tool_id)
        assert defn.risk_level == ToolRiskLevel.READ_ONLY
        assert defn.confirmation_policy.always_required is False
