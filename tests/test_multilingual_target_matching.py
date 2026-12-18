"""Tests for Part 8.4 EN/HI/Hinglish target-request parsing, aliases, & negation."""

from __future__ import annotations

from jarvis_lite.vision.targeting.multilingual_aliases import (
    are_reviewed_aliases,
    parse_target_request,
)


def test_discovery_and_negation_preserved() -> None:
    r1 = parse_target_request("Save button dhundo.")
    assert r1.discovery_only is True
    assert r1.requested_action == "find"
    assert r1.normalized_target_text == "Save"
    assert r1.requested_role == "BUTTON"

    r2 = parse_target_request("Save par click mat karo.")
    assert r2.negated is True
    assert r2.discovery_only is True
    assert r2.requested_action == "find"

    r3 = parse_target_request("Cancel button nahi, Apply button dhundo.")
    assert r3.discovery_only is True
    assert r3.normalized_target_text == "Apply"
    assert r3.requested_role == "BUTTON"


def test_hindi_and_hinglish_click_and_aliases() -> None:
    r_hi = parse_target_request("सेटिंग्स बटन पर क्लिक करो।")
    assert r_hi.requested_action == "click"
    assert r_hi.discovery_only is False
    assert r_hi.requested_role == "BUTTON"
    assert are_reviewed_aliases(r_hi.normalized_target_text, "Settings")

    assert are_reviewed_aliases("Search", "खोजें")
    assert not are_reviewed_aliases("Save", "Save As")
    assert not are_reviewed_aliases("Delete", "Remove")


def test_reference_extraction() -> None:
    r = parse_target_request("Click browser element B005.")
    assert r.selected_element_reference == "B005"
    assert r.requested_action == "click"
