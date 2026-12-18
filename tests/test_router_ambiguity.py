"""Ambiguous-target, incomplete-slot, and conversational-question tests."""

from __future__ import annotations

from jarvis_lite.brain.models import RouteType, RoutingDecisionStatus
from jarvis_lite.brain.router import BrainRouter
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def _router() -> BrainRouter:
    treg = ToolRegistry()
    register_builtin_tools(treg, finalize=True)
    return BrainRouter(tool_registry=treg)


def test_ambiguous_demonstrative_phrases_never_guess_target() -> None:
    r = _router()
    for phrase in (
        "Open that thing",
        "Woh kholo",
        "Woh cheez kholo",
        "Usko band karo",
        "File open karo",
        "Dusri wali chalao",
        "Set volume",
        "Find resume.pdf",
        "Python project setup karo",
    ):
        dec = r.route(phrase)
        assert dec.status == RoutingDecisionStatus.CLARIFICATION_REQUIRED, f"Expected clarification for {phrase}, got {dec}"
        assert dec.route_type == RouteType.CLARIFICATION
        assert dec.clarification is not None
        assert len(dec.clarification.question) > 5
        assert dec.tool_proposal is None


def test_conversational_questions_never_auto_search_web_or_open_apps() -> None:
    r = _router()
    for q in ("Is Chrome a good browser?", "Explain quantum computing"):
        dec = r.route(q)
        assert dec.status == RoutingDecisionStatus.FALLBACK_REQUIRED
        assert dec.route_type == RouteType.FUTURE_LOCAL_MODEL
        assert dec.tool_proposal is None
