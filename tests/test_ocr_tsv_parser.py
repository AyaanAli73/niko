"""Tests for Part 8.3 strict UTF-8 Tesseract TSV parser and confidence classification."""

from __future__ import annotations

import pytest

from jarvis_lite.vision.visual.errors import VisualObservationError
from jarvis_lite.vision.visual.models import ImageTransform, OCRConfidenceCategory
from jarvis_lite.vision.visual.tsv_parser import parse_tesseract_tsv


def _tx(w: int = 400, h: int = 200) -> ImageTransform:
    return ImageTransform(
        source_coordinate_space="physical_screen_pixels",
        capture_origin_x=10,
        capture_origin_y=20,
        original_image_width=w,
        original_image_height=h,
        crop_width=w,
        crop_height=h,
        processed_image_width=w,
        processed_image_height=h,
        mapping_verified=True,
    )


def test_parse_english_hindi_and_confidence_categories() -> None:
    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "1\t1\t0\t0\t0\t0\t0\t0\t400\t200\t-1\t\n"
        "5\t1\t1\t1\t1\t1\t10\t10\t60\t20\t92.5\tSearch\n"
        "5\t1\t1\t1\t1\t2\t80\t10\t70\t20\t72.0\tखोजें\n"
        "5\t1\t1\t1\t2\t1\t10\t45\t50\t20\t41.0\tBlur\n"
    ).encode("utf-8")
    words, lines, complete, trunc, warnings = parse_tesseract_tsv(tsv, _tx())
    assert complete is True
    assert trunc == ()
    assert len(words) == 3
    assert len(lines) == 2
    assert words[0].word_reference == "O001"
    assert words[0].confidence_category == OCRConfidenceCategory.HIGH
    assert words[1].safe_display_text == "खोजें"
    assert words[1].confidence_category == OCRConfidenceCategory.REVIEW
    assert words[2].confidence_category == OCRConfidenceCategory.LOW
    assert any("low confidence" in w.lower() for w in warnings)
    assert lines[0].line_reference == "OL001"
    assert lines[0].safe_recognized_text == "Search खोजें"
    assert words[0].physical_screen_bounds is not None
    assert (words[0].physical_screen_bounds.left, words[0].physical_screen_bounds.top) == (20, 30)


def test_parse_rejects_invalid_utf8_and_out_of_bounds() -> None:
    with pytest.raises(VisualObservationError) as exc1:
        parse_tesseract_tsv(b"\xff\xfe", _tx())
    assert exc1.value.code == "OCR_OUTPUT_INVALID"

    bad_box = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t380\t10\t50\t20\t90.0\tOverflow\n"
    ).encode("utf-8")
    with pytest.raises(VisualObservationError) as exc2:
        parse_tesseract_tsv(bad_box, _tx(400, 200))
    assert exc2.value.code == "OCR_OUTPUT_INVALID"


def test_parse_enforces_max_words_truncation() -> None:
    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t10\t10\t30\t20\t90.0\tOne\n"
        "5\t1\t1\t1\t1\t2\t50\t10\t30\t20\t90.0\tTwo\n"
    ).encode("utf-8")
    words, _lines, complete, trunc, _w = parse_tesseract_tsv(tsv, _tx(), max_words=1)
    assert len(words) == 1
    assert complete is False
    assert "max_words_reached" in trunc
