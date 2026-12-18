"""Case-insensitive, Unicode-preserving, single-component filename matching."""

from __future__ import annotations

import fnmatch

from jarvis_lite.tools.file_control.errors import FileControlError
from jarvis_lite.tools.file_control.models import MatchMode


def validate_filename_query(query: str, match_mode: MatchMode) -> str:
    """Validate filename query text without rewriting Unicode/Hindi/Hinglish characters."""
    if not isinstance(query, str):
        raise FileControlError("INVALID_SEARCH_FILTER", "Search query must be a string.")
    cleaned = query.strip()
    if not cleaned:
        raise FileControlError("INVALID_SEARCH_FILTER", "Search query cannot be empty.")
    if len(cleaned) > 255:
        raise FileControlError("INVALID_SEARCH_FILTER", "Filename query exceeds 255 characters.")
    if "\x00" in cleaned or any(ord(ch) < 32 for ch in cleaned):
        raise FileControlError("INVALID_SEARCH_FILTER", "Search query contains control characters.")
    if "/" in cleaned or "\\" in cleaned:
        raise FileControlError(
            "INVALID_SEARCH_FILTER",
            "Filename query must match single entry names only (use 'subpath' for subdirectories).",
        )
    if match_mode == MatchMode.GLOB and "**" in cleaned:
        raise FileControlError(
            "INVALID_SEARCH_FILTER",
            "Recursive '**' path globs are not supported; matching operates on single filenames only.",
        )
    return cleaned


def matches_filename(name: str, query: str | None, match_mode: MatchMode) -> bool:
    """Return True if filename matches query under the requested MatchMode (Unicode case-insensitive)."""
    if query is None:
        return True
    q_cf = query.casefold()
    name_cf = name.casefold()
    stem_cf = name.rsplit(".", 1)[0].casefold() if "." in name else name_cf

    if match_mode == MatchMode.EXACT:
        return name_cf == q_cf or stem_cf == q_cf
    if match_mode == MatchMode.PREFIX:
        return name_cf.startswith(q_cf) or stem_cf.startswith(q_cf)
    if match_mode == MatchMode.SUFFIX:
        return name_cf.endswith(q_cf) or stem_cf.endswith(q_cf)
    if match_mode == MatchMode.GLOB:
        return fnmatch.fnmatchcase(name_cf, q_cf)
    return q_cf in name_cf
