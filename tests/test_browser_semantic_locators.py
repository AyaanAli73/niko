"""Tests for Part 8.2 semantic locator descriptors & duplicate-control ambiguity detection."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.vision.browser.dom_reader import build_elements_from_raw, compute_document_identity


def test_duplicate_button_names_flagged_ambiguous_without_first_match_bias() -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ConfigurationManager(project_root=root).load().config
    raw = {
        "title": "Dup Test",
        "url": "http://127.0.0.1:8000/index.html",
        "time_origin": "1",
        "viewport_width": 1280,
        "viewport_height": 720,
        "elements": [
            {"token": "n1", "tag": "button", "role": "button", "raw_name": "Save", "scope": "main", "rect": {"x": 10, "y": 10, "width": 80, "height": 30}},
            {"token": "n2", "tag": "button", "role": "button", "raw_name": "Save", "scope": "dialog", "rect": {"x": 10, "y": 60, "width": 80, "height": 30}},
            {"token": "n3", "tag": "button", "role": "button", "raw_name": "Unique", "test_id": "btn-uniq", "rect": {"x": 10, "y": 110, "width": 80, "height": 30}},
        ],
    }
    els, _, _ = build_elements_from_raw(
        raw,
        cfg=cfg.screen.browser,
        trusted_session_id="s",
        browser_session_id="bs",
        page_id="p1",
        nav_generation=1,
        document_identity=compute_document_identity(raw),
        observation_id="o1",
        expires_at="2099-01-01T00:00:00+00:00",
    )
    assert els[0].locator_descriptor.ambiguous is True
    assert els[0].locator_descriptor.match_count == 2
    assert els[1].locator_descriptor.ambiguous is True
    assert els[2].locator_descriptor.ambiguous is False
    assert els[2].locator_descriptor.locator_kind == "test_id"
