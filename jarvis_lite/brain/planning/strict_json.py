"""Dedicated standard-library strict JSON parser rejecting prose wrapping, duplicates, and NaN/Inf."""

from __future__ import annotations

import json
from typing import Any

from jarvis_lite.brain.planning.errors import (
    AI_JSON_DUPLICATE_KEY,
    AI_JSON_INVALID,
    AIPlannerError,
)


def _check_depth_and_size(
    obj: Any,
    *,
    max_depth: int,
    max_items: int,
    _depth: int = 0,
    _counter: list[int] | None = None,
) -> None:
    if _counter is None:
        _counter = [0]
    if _depth > max_depth:
        raise AIPlannerError(
            f"JSON nesting depth exceeds safety cap ({max_depth}).",
            AI_JSON_INVALID,
        )
    if isinstance(obj, dict):
        _counter[0] += len(obj)
        if _counter[0] > max_items:
            raise AIPlannerError(
                f"JSON total item count exceeds cap ({max_items}).",
                AI_JSON_INVALID,
            )
        for k, v in obj.items():
            if not isinstance(k, str):
                raise AIPlannerError("All JSON object keys must be strings.", AI_JSON_INVALID)
            _check_depth_and_size(
                v,
                max_depth=max_depth,
                max_items=max_items,
                _depth=_depth + 1,
                _counter=_counter,
            )
    elif isinstance(obj, list):
        _counter[0] += len(obj)
        if _counter[0] > max_items:
            raise AIPlannerError(
                f"JSON total item count exceeds cap ({max_items}).",
                AI_JSON_INVALID,
            )
        for item in obj:
            _check_depth_and_size(
                item,
                max_depth=max_depth,
                max_items=max_items,
                _depth=_depth + 1,
                _counter=_counter,
            )


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise AIPlannerError(
                f"Duplicate JSON object key '{k}' rejected.",
                AI_JSON_DUPLICATE_KEY,
            )
        out[k] = v
    return out


def _reject_non_finite(constant: str) -> Any:
    raise AIPlannerError(
        f"Non-finite numeric JSON constant '{constant}' is forbidden.",
        AI_JSON_INVALID,
    )


def parse_strict_json(
    raw: str | bytes,
    *,
    max_bytes: int = 8192,
    max_depth: int = 12,
    max_collection_items: int = 64,
) -> dict[str, Any]:
    """Parse strictly one top-level UTF-8 JSON object without prose extraction or repair."""
    if isinstance(raw, bytes):
        if len(raw) > max_bytes:
            raise AIPlannerError(
                f"Model response exceeds maximum allowed size ({max_bytes} bytes).",
                AI_JSON_INVALID,
            )
        try:
            text = raw.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise AIPlannerError(f"Invalid UTF-8 in structured response: {exc}", AI_JSON_INVALID) from exc
    elif isinstance(raw, str):
        try:
            encoded = raw.encode("utf-8", errors="strict")
        except UnicodeEncodeError as exc:
            raise AIPlannerError(f"Invalid Unicode scalar value in response: {exc}", AI_JSON_INVALID) from exc
        if len(encoded) > max_bytes:
            raise AIPlannerError(
                f"Model response exceeds maximum allowed size ({max_bytes} bytes).",
                AI_JSON_INVALID,
            )
        text = raw
    else:
        raise AIPlannerError("Structured response must be str or bytes.", AI_JSON_INVALID)

    stripped = text.strip()
    if not stripped:
        raise AIPlannerError("Empty structured model response.", AI_JSON_INVALID)
    if not stripped.startswith("{"):
        raise AIPlannerError(
            "Model response must be a raw JSON object without leading prose or markdown.",
            AI_JSON_INVALID,
        )

    decoder = json.JSONDecoder(
        object_pairs_hook=_reject_duplicate_keys,
        parse_constant=_reject_non_finite,
    )
    try:
        parsed, end_idx = decoder.raw_decode(stripped, 0)
    except AIPlannerError:
        raise
    except json.JSONDecodeError as exc:
        raise AIPlannerError(f"Malformed JSON syntax: {exc}", AI_JSON_INVALID) from exc

    trailing = stripped[end_idx:].strip()
    if trailing:
        raise AIPlannerError(
            "Model response contained unexpected trailing text or multiple JSON objects.",
            AI_JSON_INVALID,
        )

    if not isinstance(parsed, dict):
        raise AIPlannerError("Top-level structured proposal must be a JSON object.", AI_JSON_INVALID)

    _check_depth_and_size(parsed, max_depth=max_depth, max_items=max_collection_items)
    return parsed
