"""Benchmark Part 8.3 preprocessing, TSV parsing, and reference lookups (Part 8.3)."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.ocr import OcrObservationService
from jarvis_lite.vision.visual.image_preprocessor import preprocess_image_bytes
from jarvis_lite.vision.visual.models import ImageTransform
from jarvis_lite.vision.visual.tesseract_assets import (
    probe_tesseract_runtime,
    verify_tessdata_assets,
)
from jarvis_lite.vision.visual.tsv_parser import parse_tesseract_tsv


def run_synthetic_benchmark() -> dict[str, object]:
    cfg = ConfigurationManager().load().config
    fixture_dir = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "ocr"
    png_bytes = (fixture_dir / "english.png").read_bytes()
    tx = ImageTransform(
        source_coordinate_space="physical_screen_pixels",
        capture_origin_x=100,
        capture_origin_y=100,
        original_image_width=320,
        original_image_height=120,
        crop_width=320,
        crop_height=120,
        processed_image_width=320,
        processed_image_height=120,
        mapping_verified=True,
    )

    t0 = time.perf_counter()
    for _ in range(10):
        preprocess_image_bytes(
            png_bytes=png_bytes,
            transform=tx,
            config=cfg.screen.ocr.preprocessing,
            mode_override="original",
        )
    pre_ms = round(((time.perf_counter() - t0) / 10.0) * 1000.0, 3)

    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t10\t10\t60\t20\t95.0\tSubmit\n"
        "5\t1\t1\t1\t1\t2\t80\t10\t60\t20\t91.2\tCancel\n"
    ).encode("utf-8")

    t1 = time.perf_counter()
    for _ in range(50):
        parse_tesseract_tsv(tsv, tx)
    tsv_ms = round(((time.perf_counter() - t1) / 50.0) * 1000.0, 3)

    svc = OcrObservationService(config=cfg, tesseract_runner=lambda *a, **k: (tsv, 1.0))
    t2 = time.perf_counter()
    obs = svc.recognize_png_bytes(
        png_bytes=png_bytes,
        transform=tx,
        session_id="bench",
        language="eng",
        preprocess_mode="none",
        tesseract_exe=Path("synthetic-tesseract.exe"),
        tessdata_dir=fixture_dir,
        skip_asset_check=True,
    )
    e2e_ms = round((time.perf_counter() - t2) * 1000.0, 3)

    return {
        "mode": "synthetic",
        "preprocess_avg_ms": pre_ms,
        "tsv_parse_avg_ms": tsv_ms,
        "pipeline_mock_e2e_ms": e2e_ms,
        "word_count": obs.word_count,
        "live_tesseract_available": bool(probe_tesseract_runtime(cfg).get("available")),
        "live_tessdata_available": bool(verify_tessdata_assets(cfg).get("available")),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark Part 8.3 OCR pipeline.")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--real-windows", action="store_true")
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = run_synthetic_benchmark()
    if args.save_report:
        out_dir = Path(__file__).resolve().parents[1] / "logs" / "benchmarks"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "part_8_3_ocr_benchmark.json"
        out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["report_path"] = str(out_file)

    print(json.dumps(report, indent=2) if args.json else f"OCR Benchmark: pre={report['preprocess_avg_ms']}ms tsv={report['tsv_parse_avg_ms']}ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
