"""Tests for Part 8.2 text-character and response-byte budgets."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.browser.dom_reader import build_elements_from_raw, compute_document_identity


def test_text_and_response_byte_budgets_enforce_partial_truncation() -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load(
        runtime_overrides={
            "screen": {
                "browser": {
                    "max_total_text_characters": 120,
                    "max_response_bytes": 4096,
                }
            }
        }
    ).config
    raw = {
        "title": "Long Page",
        "url": "http://127.0.0.1:8000/index.html",
        "time_origin": "1",
        "viewport_width": 1280,
        "viewport_height": 720,
        "elements": [
            {"token": f"n{i}", "tag": "button", "role": "button", "raw_name": "Button Label " * 4, "rect": {"x": 10, "y": 10, "width": 80, "height": 30}}
            for i in range(15)
        ],
    }
    els, _, trunc = build_elements_from_raw(
        raw,
        cfg=cfg.screen.browser,
        trusted_session_id="s",
        browser_session_id="bs",
        page_id="p",
        nav_generation=1,
        document_identity=compute_document_identity(raw),
        observation_id="o",
        expires_at="2099-01-01T00:00:00+00:00",
    )
    assert len(els) < 15
    assert len(trunc) > 0
