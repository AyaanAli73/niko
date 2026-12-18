"""Tests for Part 9.2 deterministic complexity classification and compound planning."""

from __future__ import annotations

from jarvis_lite.agent.planner import ComplexityClass, MultiStepPlanner, classify_instruction_complexity
from jarvis_lite.config import ConfigurationManager
from jarvis_lite.tools.catalog import register_builtin_tools
from jarvis_lite.tools.registry import ToolRegistry


def _planner() -> MultiStepPlanner:
    cfg = ConfigurationManager().load().config
    reg = register_builtin_tools(ToolRegistry())
    return MultiStepPlanner(config=cfg, tool_registry=reg)


def test_quoted_and_phrase_not_split_into_compound() -> None:
    res = _planner().plan('Search YouTube for "Tom and Jerry"', job_id="j1")
    assert res.status == "READY"
    assert res.used_model is False
    assert res.validated_plan is not None
    assert len(res.validated_plan.steps) == 1
    assert res.validated_plan.steps[0].tool_id == "browser.search_youtube"
    assert res.validated_plan.steps[0].arguments["query"] == "Tom and Jerry"


def test_compound_chrome_youtube_play_plan() -> None:
    res = _planner().plan("Open Chrome, search YouTube for Tom and Jerry, and play the first video", job_id="j2")
    assert res.status == "READY"
    assert res.complexity == ComplexityClass.COMPOUND_DETERMINISTIC
    assert res.used_model is False
    steps = res.validated_plan.steps
    assert [s.tool_id for s in steps] == ["browser.launch", "browser.search_youtube", "browser.play_result"]
    assert steps[1].arguments["query"] == "Tom and Jerry"
    assert steps[1].depends_on == ("s1",)
    assert steps[2].depends_on == ("s2",)


def test_compound_notepad_type_and_hinglish_and_safety() -> None:
    p = _planner()
    r1 = p.plan('Open Notepad and type "Hello Jarvis"', job_id="j3")
    assert r1.status == "READY"
    assert [s.tool_id for s in r1.validated_plan.steps] == ["apps.open", "text.type"]
    assert r1.validated_plan.steps[1].arguments == {"target": "notepad", "text": "Hello Jarvis"}

    r2 = p.plan("Chrome kholo aur YouTube pe lo-fi music search karo aur pehla video chalao", job_id="j4")
    assert r2.status == "READY"
    assert [s.tool_id for s in r2.validated_plan.steps] == ["browser.launch", "browser.search_youtube", "browser.play_result"]

    assert classify_instruction_complexity("Delete all files on my desktop") == ComplexityClass.UNSUPPORTED_OR_BLOCKED
    assert classify_instruction_complexity("Open that thing") == ComplexityClass.CLARIFICATION_REQUIRED
