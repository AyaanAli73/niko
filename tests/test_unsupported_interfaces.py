"""Tests for Part 8.5 unsupported interface detection and manual takeover."""

from __future__ import annotations

from jarvis_lite.vision.verification import assess_interface_support


def test_games_canvas_protected_and_custom_rejected_with_manual_takeover() -> None:
    g = assess_interface_support(process_name="game.exe", window_title="Game", has_semantic_targets=False)
    assert not g.supported and g.category == "game_or_3d" and g.manual_takeover_required and not g.allow_coordinate_fallback

    c = assess_interface_support(process_name="chrome.exe", control_type="CANVAS", has_semantic_targets=False)
    assert not c.supported and c.category == "canvas_or_webgl"

    p = assess_interface_support(window_title="User Account Control", is_protected=True)
    assert not p.supported and p.category == "protected_or_uac"

    ok = assess_interface_support(process_name="notepad.exe", window_title="Untitled", has_semantic_targets=True)
    assert ok.supported and ok.category == "supported"
