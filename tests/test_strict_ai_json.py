"""Tests for strict stdlib JSON parsing rejecting prose, duplicate keys, NaN/Inf, & depth overflow."""

from __future__ import annotations

import pytest

from jarvis_lite.brain.planning.errors import AI_JSON_DUPLICATE_KEY, AI_JSON_INVALID, AIPlannerError
from jarvis_lite.brain.planning.strict_json import parse_strict_json


@pytest.mark.parametrize(
    ("raw", "expected_code"),
    [
        ("", AI_JSON_INVALID),
        ("Here is JSON:\n{\"schema_version\":1,\"kind\":\"answer\",\"text\":\"hi\"}", AI_JSON_INVALID),
        ("{\"schema_version\":1,\"kind\":\"answer\",\"text\":\"hi\"} trailing", AI_JSON_INVALID),
        ("{\"schema_version\":1,\"kind\":\"answer\"}{\"schema_version\":1}", AI_JSON_INVALID),
        ("{\"schema_version\":1,\"kind\":\"action\",\"tool_id\":\"apps.open\"", AI_JSON_INVALID),
        ("{\"schema_version\":1,\"kind\":\"answer\",\"text\":\"a\",\"text\":\"b\"}", AI_JSON_DUPLICATE_KEY),
        ("{\"schema_version\":1,\"x\":NaN}", AI_JSON_INVALID),
        ("{\"schema_version\":1,\"x\":Infinity}", AI_JSON_INVALID),
        ("[\"not_an_object\"]", AI_JSON_INVALID),
        (b"\xff\xfe\xfd", AI_JSON_INVALID),
    ],
)
def test_strict_json_rejects_malformed_and_insecure_inputs(raw: str | bytes, expected_code: str) -> None:
    with pytest.raises(AIPlannerError) as exc:
        parse_strict_json(raw)
    assert exc.value.error_code == expected_code


def test_strict_json_rejects_excessive_depth_and_oversized_bytes() -> None:
    nested = '{"a":' * 15 + "1" + "}" * 15
    with pytest.raises(AIPlannerError) as exc1:
        parse_strict_json(nested, max_depth=8)
    assert exc1.value.error_code == AI_JSON_INVALID

    with pytest.raises(AIPlannerError) as exc2:
        parse_strict_json('{"k":"' + ("x" * 200) + '"}', max_bytes=64)
    assert exc2.value.error_code == AI_JSON_INVALID
