"""Deterministic catalog of safe HTTPS website aliases for JARVIS Lite (Part 3.1)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WebsiteAliasEntry:
    alias: str
    display_name: str
    url: str
    aliases: tuple[str, ...]


WEBSITE_CATALOG: tuple[WebsiteAliasEntry, ...] = (
    WebsiteAliasEntry(
        alias="google",
        display_name="Google",
        url="https://www.google.com/",
        aliases=("google", "google website", "google homepage"),
    ),
    WebsiteAliasEntry(
        alias="youtube",
        display_name="YouTube",
        url="https://www.youtube.com/",
        aliases=("youtube", "youtube website", "youtube homepage"),
    ),
    WebsiteAliasEntry(
        alias="github",
        display_name="GitHub",
        url="https://github.com/",
        aliases=("github", "github website"),
    ),
    WebsiteAliasEntry(
        alias="wikipedia",
        display_name="Wikipedia",
        url="https://www.wikipedia.org/",
        aliases=("wikipedia", "wikipedia website"),
    ),
    WebsiteAliasEntry(
        alias="gmail",
        display_name="Gmail",
        url="https://mail.google.com/",
        aliases=("gmail", "gmail website"),
    ),
    WebsiteAliasEntry(
        alias="stackoverflow",
        display_name="Stack Overflow",
        url="https://stackoverflow.com/",
        aliases=("stackoverflow", "stack overflow", "stackoverflow website"),
    ),
)

_ALIAS_MAP: dict[str, WebsiteAliasEntry] = {}
for _entry in WEBSITE_CATALOG:
    for _name in _entry.aliases:
        _ALIAS_MAP[_name] = _entry


def resolve_website_alias(raw_target: str) -> WebsiteAliasEntry | None:
    """Resolve an exact known website alias to its canonical HTTPS entry."""
    cleaned = " ".join(str(raw_target or "").strip().lower().split())
    if not cleaned:
        return None
    return _ALIAS_MAP.get(cleaned)


def list_website_aliases() -> tuple[WebsiteAliasEntry, ...]:
    """Return the fixed deterministic website alias catalog."""
    return WEBSITE_CATALOG
