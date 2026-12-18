"""Synthetic fixture & optional real-Windows OCR smoke test (Part 8.3)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.models import ObservationStatus
from jarvis_lite.vision.ocr import OcrObservationService
from jarvis_lite.vision.visual.models import ImageTransform
from jarvis_lite.vision.visual.tesseract_assets import (
    probe_tesseract_runtime,
    verify_tessdata_assets,
)


def _mock_tsv_for_fixture(expected_text: str) -> bytes:
    header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
    rows = [header]
    x = 12
    for idx, tok in enumerate(expected_text.split(), start=1):
        w = max(20, len(tok) * 10)
        rows.append(f"5\t1\t1\t1\t1\t{idx}\t{x}\t20\t{w}\t22\t94.5\t{tok}")
        x += w + 8
    return ("\n".join(rows) + "\n").encode("utf-8")


def run_fixture_smoke(language: str = "eng+hin", psm: int = 11) -> dict[str, object]:
    cfg = ConfigurationManager().load().config
    fixture_dir = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "ocr"
    img_bytes = (fixture_dir / "mixed_language.png").read_bytes()
    expected = "Search खोजें Open"

    def fake_runner(*_args: object, **_kwargs: object) -> tuple[bytes, float]:
        return _mock_tsv_for_fixture(expected), 1.2

    svc = OcrObservationService(config=cfg, tesseract_runner=fake_runner)
    obs = svc.recognize_png_bytes(
        png_bytes=img_bytes,
        transform=ImageTransform(
            source_coordinate_space="physical_screen_pixels",
            capture_origin_x=50,
            capture_origin_y=60,
            original_image_width=400,
            original_image_height=140,
            crop_width=400,
            crop_height=140,
            processed_image_width=400,
            processed_image_height=140,
            mapping_verified=True,
        ),
        session_id="ocr-smoke",
        language=language,
        psm=psm,
        preprocess_mode="none",
        require_enabled=False,
        tesseract_exe=Path("synthetic-tesseract.exe"),
        tessdata_dir=fixture_dir,
        skip_asset_check=True,
    )
    return {
        "mode": "fixture",
        "status": "PASSED" if obs.status == ObservationStatus.OBSERVED and obs.word_count == 3 else "FAILED",
        "word_count": obs.word_count,
        "line_count": obs.line_count,
        "recognized_lines": [ln.safe_recognized_text for ln in obs.lines],
        "first_word_screen_bounds": obs.words[0].physical_screen_bounds.to_dict() if obs.words and obs.words[0].physical_screen_bounds else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Part 8.3 OCR smoke test.")
    parser.add_argument("--fixture", action="store_true")
    parser.add_argument("--real-windows", action="store_true")
    parser.add_argument("--fixture-window", action="store_true")
    parser.add_argument("--language", type=str, default="eng+hin")
    parser.add_argument("--psm", type=int, default=11)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.real_windows or args.fixture_window:
        cfg = ConfigurationManager().load().config
        rt = probe_tesseract_runtime(cfg)
        assets = verify_tessdata_assets(cfg, language_mode=args.language)
        if not rt.get("available") or not assets.get("available"):
            payload = {
                "mode": "real_windows",
                "status": "VERIFICATION_PENDING",
                "runtime": rt,
                "assets": assets,
            }
            print(json.dumps(payload, indent=2) if args.json else "OCR runtime or tessdata missing (VERIFICATION_PENDING).")
            return 3
        svc = OcrObservationService(config=cfg)
        obs = svc.inspect_active_window_ocr(
            session_id="live-smoke",
            language=args.language,
            psm=args.psm,
            require_enabled=False,
        )
        ok = obs.status == ObservationStatus.OBSERVED
        payload = {"mode": "real_windows", "status": "PASSED" if ok else "FAILED", "observation": obs.to_safe_dict()}
        print(json.dumps(payload, indent=2) if args.json else f"Live OCR: {payload['status']} ({obs.word_count} words)")
        return 0 if ok else 1

    payload = run_fixture_smoke(language=args.language, psm=args.psm)
    print(json.dumps(payload, indent=2) if args.json else f"OCR Smoke: {payload['status']} ({payload['word_count']} words)")
    return 0 if payload["status"] == "PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
