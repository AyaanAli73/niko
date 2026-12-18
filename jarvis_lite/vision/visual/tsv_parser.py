"""Strict UTF-8 Tesseract TSV parser with coordinate mapping & confidence classification."""

from __future__ import annotations

from collections import defaultdict
from typing import Sequence

from jarvis_lite.vision.models import PhysicalBounds, PrivacyClassification
from jarvis_lite.vision.visual.coordinate_mapper import (
    transform_processed_box_to_original,
    transform_processed_box_to_screen,
)
from jarvis_lite.vision.visual.errors import VisualObservationError
from jarvis_lite.vision.visual.models import (
    ImageTransform,
    OCRLine,
    OCRWord,
    classify_ocr_confidence,
)

EXPECTED_TSV_COLUMNS = (
    "level",
    "page_num",
    "block_num",
    "par_num",
    "line_num",
    "word_num",
    "left",
    "top",
    "width",
    "height",
    "conf",
    "text",
)


def _union_bounds(boxes: Sequence[PhysicalBounds]) -> PhysicalBounds:
    left = min(b.left for b in boxes)
    top = min(b.top for b in boxes)
    right = max(b.right for b in boxes)
    bottom = max(b.bottom for b in boxes)
    return PhysicalBounds(left=left, top=top, right=right, bottom=bottom)


def parse_tesseract_tsv(
    tsv_bytes: bytes,
    transform: ImageTransform,
    max_words: int = 1500,
    privacy_classification: PrivacyClassification = PrivacyClassification.PUBLIC_CHROME,
) -> tuple[tuple[OCRWord, ...], tuple[OCRLine, ...], bool, tuple[str, ...], tuple[str, ...]]:
    """Parse Tesseract TSV stdout into validated OCRWord and OCRLine tuples."""
    try:
        text = tsv_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise VisualObservationError(
            "OCR_OUTPUT_INVALID",
            f"Tesseract TSV output is not valid UTF-8: {exc}",
        ) from exc

    lines_raw = text.splitlines()
    if not lines_raw:
        raise VisualObservationError("OCR_OUTPUT_INVALID", "Tesseract TSV output is empty.")

    header = tuple(col.strip() for col in lines_raw[0].split("\t"))
    if header != EXPECTED_TSV_COLUMNS:
        raise VisualObservationError(
            "OCR_OUTPUT_INVALID",
            f"Unexpected Tesseract TSV header: {header!r}",
        )

    words: list[OCRWord] = []
    truncated = False
    truncation_reasons: list[str] = []
    warnings: list[str] = []

    max_w = transform.processed_image_width
    max_h = transform.processed_image_height

    for row_idx, raw_row in enumerate(lines_raw[1:], start=2):
        if not raw_row.strip():
            continue
        parts = raw_row.split("\t")
        if len(parts) != 12:
            raise VisualObservationError(
                "OCR_OUTPUT_INVALID",
                f"Malformed TSV row {row_idx}: expected 12 columns, got {len(parts)}.",
            )
        try:
            level = int(parts[0])
            page_num = int(parts[1])
            block_num = int(parts[2])
            par_num = int(parts[3])
            line_num = int(parts[4])
            word_num = int(parts[5])
            left = int(parts[6])
            top = int(parts[7])
            width = int(parts[8])
            height = int(parts[9])
            conf = float(parts[10])
        except ValueError as exc:
            raise VisualObservationError(
                "OCR_OUTPUT_INVALID",
                f"Invalid numeric field in TSV row {row_idx}: {exc}",
            ) from exc

        word_text = parts[11].strip()
        if level != 5 or conf < 0.0 or not word_text:
            # Structural container row (page/block/par/line) or empty token.
            continue

        if width <= 0 or height <= 0 or left < 0 or top < 0:
            raise VisualObservationError(
                "OCR_OUTPUT_INVALID",
                f"Negative or zero-dimension bounding box in TSV row {row_idx}.",
            )
        if max_w > 0 and (left + width) > max_w:
            raise VisualObservationError(
                "OCR_OUTPUT_INVALID",
                f"Word box exceeds processed image width in TSV row {row_idx}.",
            )
        if max_h > 0 and (top + height) > max_h:
            raise VisualObservationError(
                "OCR_OUTPUT_INVALID",
                f"Word box exceeds processed image height in TSV row {row_idx}.",
            )

        if len(words) >= max_words:
            truncated = True
            if "max_words_reached" not in truncation_reasons:
                truncation_reasons.append("max_words_reached")
            break

        processed_box = PhysicalBounds(
            left=left,
            top=top,
            right=left + width,
            bottom=top + height,
        )
        original_box = transform_processed_box_to_original(
            left=left,
            top=top,
            width=width,
            height=height,
            transform=transform,
        )
        screen_box = transform_processed_box_to_screen(
            left=left,
            top=top,
            width=width,
            height=height,
            transform=transform,
        )
        category = classify_ocr_confidence(conf)

        flags: list[str] = []
        if category.value == "LOW":
            flags.append("low_confidence")
        elif category.value == "REVIEW":
            flags.append("needs_review")
        if screen_box is None:
            flags.append("screen_mapping_unverified")

        ref_id = f"O{len(words) + 1:03d}"
        words.append(
            OCRWord(
                word_reference=ref_id,
                raw_recognized_text=word_text,
                safe_display_text=word_text,
                engine_confidence=round(conf, 2),
                confidence_category=category,
                block_number=block_num,
                paragraph_number=par_num,
                line_number=line_num,
                word_number=word_num,
                processed_image_bounds=processed_box,
                original_image_bounds=original_box,
                physical_screen_bounds=screen_box,
                screen_mapping_verified=screen_box is not None,
                quality_flags=tuple(flags),
                privacy_classification=privacy_classification,
                reference_eligible=True,
            )
        )
        # Preserve grouping key via tuple order (words are already in TSV reading order)
        _ = page_num

    grouped: dict[tuple[int, int, int], list[OCRWord]] = defaultdict(list)
    for word in words:
        grouped[(word.block_number, word.paragraph_number, word.line_number)].append(word)

    ocr_lines: list[OCRLine] = []
    for idx, (_key, group_words) in enumerate(grouped.items(), start=1):
        ordered_refs = tuple(w.word_reference for w in group_words)
        line_text = " ".join(w.safe_display_text for w in group_words)
        boxes = [w.original_image_bounds for w in group_words]
        confs = [w.engine_confidence for w in group_words if w.engine_confidence is not None]
        mean_conf = round(sum(confs) / len(confs), 2) if confs else None
        line_flags: list[str] = []
        if mean_conf is not None and mean_conf < 60.0:
            line_flags.append("low_confidence_line")
        elif mean_conf is not None and mean_conf < 85.0:
            line_flags.append("review_line")
        ocr_lines.append(
            OCRLine(
                line_reference=f"OL{idx:03d}",
                ordered_word_references=ordered_refs,
                safe_recognized_text=line_text,
                image_bounds=_union_bounds(boxes),
                confidence_summary=mean_conf,
                quality_flags=tuple(line_flags),
            )
        )

    if any(w.confidence_category.value == "LOW" for w in words):
        warnings.append("Some recognized words have low confidence (< 60).")

    complete = not truncated
    return tuple(words), tuple(ocr_lines), complete, tuple(truncation_reasons), tuple(warnings)
