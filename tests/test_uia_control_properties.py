"""Tests for Part 8.1 UIA control-type mapping and state representation."""

from __future__ import annotations

from jarvis_lite.vision.models import CanonicalControlType
from jarvis_lite.vision.windows.control_mapper import map_uia_control_type


def test_uia_control_type_mapping_and_unknown_distinction() -> None:
    assert map_uia_control_type(50000) == CanonicalControlType.BUTTON
    assert map_uia_control_type(50004) == CanonicalControlType.EDIT
    assert map_uia_control_type(50030) == CanonicalControlType.DOCUMENT
    assert map_uia_control_type(50032) == CanonicalControlType.WINDOW
    assert map_uia_control_type(99999) == CanonicalControlType.UNKNOWN
    assert map_uia_control_type(None) == CanonicalControlType.UNKNOWN
