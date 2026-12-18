"""Tests for literal-aware command normalization, assistant prefixes, and positional politeness."""

from __future__ import annotations

import pytest

from jarvis_lite.brain.normalizer import CommandNormalizationError, normalize_for_routing


def test_assistant_prefixes_and_politeness_stripped_safely() -> None:
    norm = normalize_for_routing("Hey Jarvis, open Chrome please")
    assert norm.original_text == "Hey Jarvis, open Chrome please"
    assert norm.assistant_prefix is not None
    assert norm.command_representation == "open Chrome"

    norm_hi = normalize_for_routing("जार्विस नोटपैड खोलो")
    assert norm_hi.command_representation == "नोटपैड खोलो"

    norm_bhai = normalize_for_routing("क्रोम खोल दो भाई")
    assert norm_bhai.command_representation == "क्रोम खोल दो"


def test_politeness_inside_quoted_payload_is_never_stripped() -> None:
    raw = 'Search YouTube for "Please Open the Door"'
    norm = normalize_for_routing(raw)
    assert norm.original_text == raw
    assert '"Please Open the Door"' in norm.command_representation
    assert norm.quoted_literals[0].literal_value == "Please Open the Door"


def test_empty_and_too_long_and_control_chars_rejected() -> None:
    with pytest.raises(CommandNormalizationError) as e_empty:
        normalize_for_routing("   ")
    assert e_empty.value.error_code == "EMPTY_INPUT"

    with pytest.raises(CommandNormalizationError) as e_long:
        normalize_for_routing("a" * 5000, max_input_characters=4096)
    assert e_long.value.error_code == "INPUT_TOO_LONG"

    with pytest.raises(CommandNormalizationError) as e_ctl:
        normalize_for_routing("open chrome\x00")
    assert e_ctl.value.error_code == "UNSUPPORTED_CONTROL_CHARS"
