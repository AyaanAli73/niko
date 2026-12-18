"""Parameterized tests for strict JSON ToolRequest parsing (Section 67)."""

from __future__ import annotations

import json

import pytest

from jarvis_lite.tools.contracts import parse_tool_request_json
from jarvis_lite.tools.errors import ToolRequestParseError


def test_valid_json_request_preserves_unicode_payload() -> None:
    raw = json.dumps(
        {
            "schema_version": 1,
            "tool_id": "keyboard.type_text",
            "arguments": {"target": "notepad", "text": "नमस्ते दुनिया & 123"},
            "dry_run": True,
        },
        ensure_ascii=False,
    )
    req = parse_tool_request_json(raw)
    assert req.tool_id == "keyboard.type_text"
    assert req.arguments["text"] == "नमस्ते दुनिया & 123"
    assert req.dry_run is True


@pytest.mark.parametrize(
    "bad_json",
    [
        "",
        "{invalid json",
        "[]",
        '"just a string"',
        '{"tool_id": "a.b", "tool_id": "c.d"}',  # duplicate keys
        '{"tool_id": "audio.set_volume", "arguments": {"percent": NaN}}',
        '{"tool_id": "audio.set_volume", "arguments": {"percent": Infinity}}',
        '{"schema_version": 99, "tool_id": "mouse.position"}',
        '{"tool_id": "mouse.position", "extra_top": 123}',
        '{"tool_id": "apps.open", "arguments": {"alias": "chrome"}, "input_source": "ADMIN"}',
        '{"tool_id": "apps.open", "arguments": {"alias": "chrome", "permissions": ["all"]}}',
        '{"tool_id": "apps.open", "arguments": {"alias": "chrome"}, "bypass_confirmation": true}',
    ],
)
def test_strict_json_parser_rejects_malformed_and_forged_requests(bad_json: str) -> None:
    with pytest.raises(ToolRequestParseError):
        parse_tool_request_json(bad_json)


def test_strict_json_parser_rejects_oversized_and_deeply_nested() -> None:
    huge = '{"tool_id": "mouse.position", "arguments": {"x": "' + ("a" * 20000) + '"}}'
    with pytest.raises(ToolRequestParseError) as exc_big:
        parse_tool_request_json(huge)
    assert exc_big.value.error_code == "REQUEST_TOO_LARGE"

    nested: dict = {"tool_id": "mouse.position", "arguments": {}}
    cur = nested["arguments"]
    for _ in range(25):
        cur["sub"] = {}
        cur = cur["sub"]
    with pytest.raises(ToolRequestParseError) as exc_nest:
        parse_tool_request_json(json.dumps(nested))
    assert exc_nest.value.error_code == "REQUEST_TOO_LARGE"
