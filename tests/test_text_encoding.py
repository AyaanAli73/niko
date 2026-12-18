"""Tests for UTF-8/UTF-16 BOM encoding detection, rejection of binary/corrupt bytes, and newline preservation."""

from __future__ import annotations

import pytest

from jarvis_lite.tools.file_control.editing.encoding import (
    detect_and_decode_bytes,
    encode_text_bytes,
    validate_text_payload_unicode,
)
from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.file_control.editing.models import NewlineStyle
from jarvis_lite.tools.file_control.editing.newline_policy import (
    detect_newline_style,
    normalize_inserted_fragment,
)
from tests.fixtures.text.fixture_builder import FIXTURE_NAMES, build_text_fixtures


def test_build_all_15_synthetic_fixtures(tmp_path) -> None:
    fx = build_text_fixtures(tmp_path, oversized_bytes=50_000)
    assert tuple(sorted(fx.keys())) == tuple(sorted(FIXTURE_NAMES))
    for p in fx.values():
        assert p.is_file()


def test_decode_utf8_utf8_bom_utf16_le_be_roundtrip() -> None:
    dec_u8 = detect_and_decode_bytes("नमस्ते 😀\r\n".encode("utf-8"))
    assert dec_u8.encoding == "utf-8" and dec_u8.bom_present is False
    assert encode_text_bytes(dec_u8.text, encoding=dec_u8.encoding, bom_present=dec_u8.bom_present) == "नमस्ते 😀\r\n".encode("utf-8")

    raw_bom = "Header\r\n".encode("utf-8-sig")
    dec_bom = detect_and_decode_bytes(raw_bom)
    assert dec_bom.encoding == "utf-8-sig" and dec_bom.bom_present is True
    assert not dec_bom.text.startswith("\ufeff")
    assert encode_text_bytes(dec_bom.text, encoding=dec_bom.encoding, bom_present=dec_bom.bom_present) == raw_bom

    raw_le = b"\xff\xfe" + "Hello UTF-16 LE\r\nनमस्ते".encode("utf-16-le")
    dec_le = detect_and_decode_bytes(raw_le)
    assert dec_le.encoding == "utf-16-le" and dec_le.bom_present is True
    assert encode_text_bytes(dec_le.text, encoding="utf-16-le", bom_present=True) == raw_le

    raw_be = b"\xfe\xff" + "Hello UTF-16 BE".encode("utf-16-be")
    dec_be = detect_and_decode_bytes(raw_be)
    assert dec_be.encoding == "utf-16-be" and dec_be.bom_present is True
    assert encode_text_bytes(dec_be.text, encoding="utf-16-be", bom_present=True) == raw_be


def test_reject_binary_nul_corrupt_bytes_and_lone_surrogates() -> None:
    with pytest.raises(TextControlError) as nul_exc:
        detect_and_decode_bytes(b"abc\x00def")
    assert nul_exc.value.error_code == "TEXT_FILE_UNSUPPORTED"

    with pytest.raises(TextControlError) as bad_u8:
        detect_and_decode_bytes(b"\xff\xfe\x00\xd8bad\x80\x81")
    assert bad_u8.value.error_code == "TEXT_ENCODING_UNSUPPORTED"

    with pytest.raises(TextControlError) as lone_sur:
        validate_text_payload_unicode("bad\ud800surrogate")
    assert lone_sur.value.error_code == "TEXT_ENCODING_UNSUPPORTED"


def test_newline_detection_and_fragment_normalization() -> None:
    assert detect_newline_style("a\r\nb\r\n") == NewlineStyle.CRLF
    assert detect_newline_style("a\nb\n") == NewlineStyle.LF
    assert detect_newline_style("a\rb\r") == NewlineStyle.CR
    assert detect_newline_style("a\r\nb\nc") == NewlineStyle.MIXED
    assert detect_newline_style("single line") == NewlineStyle.NONE

    assert normalize_inserted_fragment("x\ny\r\nz", target_style=NewlineStyle.CRLF) == "x\r\ny\r\nz"
    assert normalize_inserted_fragment("x\r\ny", target_style=NewlineStyle.LF) == "x\ny"
    assert normalize_inserted_fragment("x\ny", target_style=NewlineStyle.NONE, default_newline="CRLF") == "x\r\ny"
    assert normalize_inserted_fragment("x\ny", target_style=NewlineStyle.MIXED, default_newline="CRLF") == "x\r\ny"
