"""Unit tests for deterministic EN/Hindi/Hinglish search command parsing, quotes, negation, and compounds."""

from __future__ import annotations

import pytest

from jarvis_lite.commands.normalizer import normalize_input
from jarvis_lite.tools.browser_control.search.search_parser import parse_search_command


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw", "exp_provider", "exp_query", "exp_mode", "exp_dry"),
    [
        ("search Google for Python tutorials", "google", "Python tutorials", "managed", False),
        ("search Python tutorials on Google", "google", "Python tutorials", "managed", False),
        ("Google search Python tutorials", "google", "Python tutorials", "managed", False),
        ("google Python tutorials", "google", "Python tutorials", "managed", False),
        ("find Python tutorials on Google", "google", "Python tutorials", "managed", False),
        ("search for Python tutorials", None, "Python tutorials", "managed", False),
        ("search YouTube for Blender animation", "youtube", "Blender animation", "managed", False),
        ("search Blender animation on YouTube", "youtube", "Blender animation", "managed", False),
        ("YouTube search Blender animation", "youtube", "Blender animation", "managed", False),
        ("Google par Python tutorial search karo", "google", "Python tutorial", "managed", False),
        ("Google pe Python tutorial dhundo", "google", "Python tutorial", "managed", False),
        ("Python tutorial Google par search karo", "google", "Python tutorial", "managed", False),
        ("Google par C++ tutorial search karo", "google", "C++ tutorial", "managed", False),
        ("YouTube pe Blender tutorial dhundo", "youtube", "Blender tutorial", "managed", False),
        ("YouTube mein C++ tutorial search kar do", "youtube", "C++ tutorial", "managed", False),
        ("Jarvis, search Google for Python", "google", "Python", "managed", False),
        ("Jarvis YouTube par Blender search karo", "youtube", "Blender", "managed", False),
        ("गूगल पर राजस्थान का इतिहास खोजो", "google", "राजस्थान का इतिहास", "managed", False),
        ("यूट्यूब पर ब्लेंडर ट्यूटोरियल खोजो", "youtube", "ब्लेंडर ट्यूटोरियल", "managed", False),
        ("जार्विस, गूगल पर पाइथन ट्यूटोरियल सर्च करो", "google", "पाइथन ट्यूटोरियल", "managed", False),
        ('search Google for "Google Chrome"', "google", "Google Chrome", "managed", False),
        ('search "what is Google" on YouTube', "youtube", "what is Google", "managed", False),
        ('Google par "coding kaise kare" search karo', "google", "coding kaise kare", "managed", False),
        ('Google par "JARVIS AI assistant" search karo', "google", "JARVIS AI assistant", "managed", False),
        ('search Google for "why not use Python"', "google", "why not use Python", "managed", False),
        ("Google par React and Node.js tutorial search karo", "google", "React and Node.js tutorial", "managed", False),
        ("search Google for Python in default browser", "google", "Python", "default", False),
        ("YouTube par Blender search karo normally", "youtube", "Blender", "default", False),
        ("search Python in normal browser", None, "Python", "default", False),
        ("Google par Python search karo --dry-run", "google", "Python", "managed", True),
        ('search Google for "--dry-run flag"', "google", "--dry-run flag", "managed", False),
        ('search Google for "open chrome"', "google", "open chrome", "managed", False),
        ('search Google for "shutdown computer"', "google", "shutdown computer", "managed", False),
    ],
)
def test_search_parser_positive_cases(
    raw: str,
    exp_provider: str | None,
    exp_query: str,
    exp_mode: str,
    exp_dry: bool,
) -> None:
    norm = normalize_input(raw)
    res = parse_search_command(norm)
    assert res.matched is True
    assert res.command_kind == "search"
    assert res.provider_id == exp_provider
    assert res.query == exp_query
    assert res.browser_mode == exp_mode
    assert res.dry_run == exp_dry
    assert not res.is_negated
    assert not res.is_compound


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw", "attr"),
    [
        ("Don't search Google for Python", "is_negated"),
        ("Do not search YouTube", "is_negated"),
        ("Google par Python search mat karo", "is_negated"),
        ("YouTube pe search mat karna", "is_negated"),
        ("गूगल पर सर्च मत करो", "is_negated"),
        ("search YouTube for Python and play the first video", "is_compound"),
        ("YouTube par Python search karo aur first video play karo", "is_compound"),
        ("search Google and download the first PDF", "is_compound"),
        ("search Google and YouTube for Python", "is_ambiguous_provider"),
        ("search", "is_missing_query"),
        ("search Google", "is_missing_query"),
        ("YouTube par search karo", "is_missing_query"),
        ("Google par dhundo", "is_missing_query"),
        ("play Blender animation on YouTube", "is_future_result_selection"),
        ("open first YouTube search result", "is_future_result_selection"),
    ],
)
def test_search_parser_safety_and_missing_cases(raw: str, attr: str) -> None:
    norm = normalize_input(raw)
    res = parse_search_command(norm)
    assert res.matched is True
    assert getattr(res, attr) is True


@pytest.mark.unit
def test_homepage_open_and_context_commands_parsed_distinctly() -> None:
    assert parse_search_command(normalize_input("open google")).matched is False
    assert parse_search_command(normalize_input("open youtube")).matched is False
    assert parse_search_command(normalize_input("last search")).command_kind == "last_search"
    assert parse_search_command(normalize_input("last YouTube search")).provider_id == "youtube"
    assert parse_search_command(normalize_input("repeat last search")).command_kind == "repeat_search"
    assert parse_search_command(normalize_input("clear search context")).command_kind == "clear_search"
