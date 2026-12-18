"""Unit tests for English, Hindi, Hinglish, and emoji UTF-16 Unicode input encoding."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.input_control.errors import InputValidationError
from jarvis_lite.tools.input_control.unicode_input import validate_and_encode_text


def test_encode_english_hindi_hinglish_and_surrogate_emoji() -> None:
    en = validate_and_encode_text("Hello, JARVIS!")
    assert en.code_point_count == 14
    assert en.utf16_unit_count == 14
    assert en.native_event_count == 28

    hi = validate_and_encode_text("नमस्ते दुनिया")
    assert hi.code_point_count == len("नमस्ते दुनिया")
    assert hi.utf16_unit_count == len("नमस्ते दुनिया")

    hg = validate_and_encode_text("Namaste, Aaj ka meeting 4:30 PM par hai!")
    assert hg.utf16_unit_count == len(hg.text)

    # Non-BMP emoji produces 2 UTF-16 code units (surrogate pair)
    emoji = validate_and_encode_text("OK 🙂")
    assert emoji.code_point_count == 4
    assert emoji.utf16_unit_count == 5
    assert emoji.native_event_count == 10


def test_unicode_input_rejects_empty_overlong_multiline_and_control_chars() -> None:
    with pytest.raises(InputValidationError) as exc_empty:
        validate_and_encode_text("")
    assert exc_empty.value.error_code == "EMPTY_TEXT_PAYLOAD"

    with pytest.raises(InputValidationError) as exc_long:
        validate_and_encode_text("a" * 51, max_length=50)
    assert exc_long.value.error_code == "TEXT_TOO_LONG"

    with pytest.raises(InputValidationError) as exc_ml:
        validate_and_encode_text("line1\nline2")
    assert exc_ml.value.error_code == "MULTILINE_NOT_ALLOWED"

    with pytest.raises(InputValidationError) as exc_ctrl:
        validate_and_encode_text("abc\x00def")
    assert exc_ctrl.value.error_code == "UNSUPPORTED_CONTROL_CHARS"
