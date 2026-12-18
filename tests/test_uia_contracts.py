"""Tests for Part 8.1 UIA typed contracts, bounds validation, and ToolRegistry entries."""

from __future__ import annotations

from jarvis_lite.tools.catalog import build_builtin_tool_definitions
from jarvis_lite.vision.models import (
    ObservationStatus,
    PhysicalBounds,
    WindowObservation,
)


def test_physical_bounds_and_observation_serialization() -> None:
    b = PhysicalBounds(left=-1200, top=50, right=-200, bottom=650)
    assert b.is_valid() is True
    assert b.width == 1000
    assert b.height == 600
    assert b.to_dict()["coordinate_space"] == "physical_screen_pixels"

    obs = WindowObservation(
        observation_id="obs_1",
        request_id="req_1",
        session_id="s1",
        source_backend="uia",
        status=ObservationStatus.OBSERVED,
    )
    d = obs.to_safe_dict()
    assert d["status"] == "OBSERVED"
    assert d["coordinate_space"] == "physical_screen_pixels"


def test_builtin_tool_registry_contains_read_only_vision_tools_only() -> None:
    tools = {t.tool_id: t for t in build_builtin_tool_definitions()}
    expected = {
        "vision.status",
        "vision.inspect_active_window",
        "vision.list_controls",
        "vision.inspect_control",
        "vision.refresh_observation",
        "vision.clear_observation_context",
    }
    assert expected.issubset(tools.keys())
    for tid in expected:
        assert tools[tid].risk_level.value == "READ_ONLY"
    # No UIA click/invoke/set_value tools in Part 8.1
    assert "vision.click" not in tools
    assert "vision.invoke" not in tools
