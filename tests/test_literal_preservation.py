"""Mandatory Section 53 literal preservation tests (casing, Unicode, paths, quotes, newlines)."""

from __future__ import annotations

from jarvis_lite.brain.models import RoutingDecisionStatus
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def _router() -> BrainRouter:
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    return BrainRouter(tool_registry=treg)


def test_mandatory_literal_search_and_file_and_typing_payloads() -> None:
    r = _router()

    d1 = r.route('Search YouTube for "C++ Game Development"')
    assert d1.status == RoutingDecisionStatus.MATCHED
    assert d1.tool_proposal is not None
    assert d1.tool_proposal.arguments["query"] == "C++ Game Development"

    d2 = r.route('Google par "React JS vs Angular" search karo')
    assert d2.status == RoutingDecisionStatus.MATCHED
    assert d2.tool_proposal is not None
    assert d2.tool_proposal.arguments["query"] == "React JS vs Angular"

    d3 = r.route('Create folder "My Python Project" on Desktop')
    assert d3.status == RoutingDecisionStatus.MATCHED
    assert d3.tool_proposal is not None
    assert d3.tool_proposal.arguments["root"] == "desktop"
    assert d3.tool_proposal.arguments["name"] == "My Python Project"

    d4 = r.route('Type "मेरा नाम अयान है।" in Notepad')
    assert d4.status == RoutingDecisionStatus.MATCHED
    assert d4.tool_proposal is not None
    assert d4.tool_proposal.tool_id == "text.type"
    assert d4.tool_proposal.arguments["target"] == "notepad"
    assert d4.tool_proposal.arguments["text"] == "मेरा नाम अयान है।"

    d5 = r.route('Write "Do not delete anything" into notes.txt')
    assert d5.status == RoutingDecisionStatus.MATCHED
    assert d5.tool_proposal is not None
    assert d5.tool_proposal.tool_id == "files.initialize_text"
    assert d5.tool_proposal.arguments["relative_path"] == "notes.txt"
    assert d5.tool_proposal.arguments["text"] == "Do not delete anything"

    d6 = r.route('Search Google for "Open Chrome and Close Notepad"')
    assert d6.status == RoutingDecisionStatus.MATCHED
    assert d6.tool_proposal is not None
    assert d6.tool_proposal.tool_id == "browser.search_google"
    assert d6.tool_proposal.arguments["query"] == "Open Chrome and Close Notepad"


def test_newlines_emoji_backslashes_and_malformed_quotes() -> None:
    r = _router()

    d_nl = r.route('Type "Line1\n    IndentedLine2 🚀" in Notepad')
    assert d_nl.status == RoutingDecisionStatus.MATCHED
    assert d_nl.tool_proposal is not None
    assert d_nl.tool_proposal.arguments["text"] == "Line1\n    IndentedLine2 🚀"

    d_bs = r.route('Search Google for "C:\\Users\\Demo\\Notes.txt"')
    assert d_bs.status == RoutingDecisionStatus.MATCHED
    assert d_bs.tool_proposal is not None
    assert d_bs.tool_proposal.arguments["query"] == "C:\\Users\\Demo\\Notes.txt"

    d_bad = r.route('Search Google for "unclosed quote')
    assert d_bad.status == RoutingDecisionStatus.INVALID_ARGUMENT
    assert d_bad.error_code == "UNBALANCED_QUOTES"
    assert d_bad.tool_proposal is None
