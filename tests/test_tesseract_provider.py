"""Tests for Part 8.3 Tesseract asset verification, language allowlist & runner validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.visual.errors import VisualObservationError
from jarvis_lite.vision.visual.tesseract_assets import (
    probe_tesseract_runtime,
    validate_language_mode,
    verify_tessdata_assets,
)
from jarvis_lite.vision.visual.tesseract_runner import run_tesseract_tsv


def test_language_allowlist_enforced() -> None:
    assert validate_language_mode("eng") == "eng"
    assert validate_language_mode("hin") == "hin"
    assert validate_language_mode("eng+hin") == "eng+hin"
    with pytest.raises(VisualObservationError) as exc_info:
        validate_language_mode("fra")
    assert exc_info.value.code == "OCR_LANGUAGE_MISSING"


def test_missing_tessdata_reported_gracefully() -> None:
    cfg = ConfigurationManager().load().config
    result = verify_tessdata_assets(cfg, language_mode="eng+hin")
    assert result["requested_language"] == "eng+hin"
    # On clean repo without downloaded models, missing_languages should be reported cleanly.
    if not result["available"]:
        assert result["error_code"] in {"OCR_LANGUAGE_MISSING", "OCR_ASSET_INVALID"}


def test_probe_runtime_never_crashes_when_missing() -> None:
    cfg = ConfigurationManager().load().config
    info = probe_tesseract_runtime(cfg)
    assert "available" in info
    if not info["available"]:
        assert info["error_code"] == "OCR_RUNTIME_MISSING"


def test_runner_rejects_non_lstm_oem_and_invalid_psm() -> None:
    with pytest.raises(VisualObservationError):
        run_tesseract_tsv(
            b"\x89PNG\r\n\x1a\n",
            Path("tesseract.exe"),
            Path("models/ocr/tessdata"),
            language="eng",
            oem=0,
        )
    with pytest.raises(VisualObservationError):
        run_tesseract_tsv(
            b"\x89PNG\r\n\x1a\n",
            Path("tesseract.exe"),
            Path("models/ocr/tessdata"),
            language="eng",
            psm=99,
        )
