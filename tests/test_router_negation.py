"""Literal-aware negation and conflicting instruction tests."""

from __future__ import annotations

from jarvis_lite.brain.models import RouteType, RoutingDecisionStatus
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def _router() -> BrainRouter:
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    return BrainRouter(tool_registry=treg)


def test_negated_commands_propose_zero_actions() -> None:
    r = _router()
    for phrase in (
        "Don't open Chrome",
        "Do not minimize Notepad",
        "Never shutdown computer",
        "Chrome mat kholo",
        "Files delete mat karo",
        "नोटपैड मत खोलो",
        "आवाज़ मत बढ़ाओ",
        "Coding workspace mat chalao",
    ):
        dec = r.route(phrase)
        assert dec.status == RoutingDecisionStatus.NEGATED, f"Failed for {phrase}: {dec}"
        assert dec.route_type == RouteType.NO_ACTION
        assert dec.tool_proposal is None
        assert dec.executed is False


def test_negation_inside_quoted_literal_remains_data() -> None:
    r = _router()
    d_srch = r.route('Search Google for "Do not open Chrome"')
    assert d_srch.status == RoutingDecisionStatus.MATCHED
    assert d_srch.tool_proposal is not None
    assert d_srch.tool_proposal.tool_id == "browser.search_google"
    assert d_srch.tool_proposal.arguments["query"] == "Do not open Chrome"

    d_write = r.route('Write "Do not delete anything" into notes.txt')
    assert d_write.status == RoutingDecisionStatus.MATCHED
    assert d_write.tool_proposal is not None
    assert d_write.tool_proposal.tool_id == "files.initialize_text"
    assert d_write.tool_proposal.arguments["text"] == "Do not delete anything"


def test_conflicting_self_correction_requests_clarification() -> None:
    r = _router()
    dec = r.route("Open Chrome wait no instead don't")
    assert dec.status == RoutingDecisionStatus.CLARIFICATION_REQUIRED
    assert dec.tool_proposal is None
