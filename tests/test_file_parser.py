"""Unit tests for EN/Hindi/Hinglish scoped file command parsing and disambiguation."""

from __future__ import annotations

import pytest

from jarvis_lite.commands.parser import parse_command
from jarvis_lite.tools.file_control.file_search_parser import parse_file_search_command


@pytest.mark.parametrize(
    ("text", "exp_cmd", "exp_root"),
    [
        ("Find report.pdf in Downloads", "files.find", "downloads"),
        ("search Python files on Desktop", "files.find", "desktop"),
        ("Downloads mein PDF dhundo", "files.find", "downloads"),
        ("Desktop par photos dikhao", "files.find", "desktop"),
        ("Documents mein aaj ki files dikhao", "files.find", "documents"),
        ("डाउनलोड्स में पीडीएफ ढूंढो", "files.find", "downloads"),
        ("what is inside Downloads", "files.list_directory", "downloads"),
        ("list folders on Desktop", "files.list_directory", "desktop"),
        ("latest PDF in Downloads", "files.find_latest", "downloads"),
        ("list approved folders", "files.list_roots", None),
        ("file 2 details", "files.get_metadata", None),
        ("clear file search context", "files.clear_search_context", None),
    ],
)
def test_multilingual_file_parser_routes_cleanly(text: str, exp_cmd: str, exp_root: str | None) -> None:
    res = parse_file_search_command(text)
    assert res.matched is True
    assert res.command_id == exp_cmd
    if exp_root is not None:
        assert res.payload.get("root") == exp_root


def test_web_search_queries_do_not_collide_with_file_parser() -> None:
    for web_cmd in (
        "search Google for PDF tutorial",
        "YouTube par python video dhundo",
        "search Python programming",
    ):
        res = parse_file_search_command(web_cmd)
        assert res.matched is False
        parsed = parse_command(web_cmd, web_cmd, [])
        assert parsed.matched_phrase == "browser search"


def test_quoted_negation_preserved_and_compound_or_blocked_rejected() -> None:
    # Literal negative phrase inside quotes must NOT trigger negation
    q_cmd = 'Find "Do not delete.txt" in Documents'
    parsed = parse_command(q_cmd, q_cmd, [])
    assert parsed.is_negated is False
    assert parsed.matched_phrase == "files find"
    assert '"query": "Do not delete.txt"' in parsed.positional_args[0]

    # Compound destructive follow-up must fail cleanly
    comp = parse_command("Find PDF files in Downloads and delete them", "Find PDF files in Downloads and delete them", [])
    assert comp.matched_phrase == "compound file command"

    # Unquoted negation rejected
    neg = parse_command("Downloads mein PDF mat dhundo", "Downloads mein PDF mat dhundo", [])
    assert neg.is_negated is True

    # Blocked system / traversal targets caught explicitly
    for bad in ("open Windows folder", r"search C:\Windows", r"find Downloads\..\..\Windows"):
        b_res = parse_file_search_command(bad)
        assert b_res.matched is True
        assert b_res.is_blocked_path is True
