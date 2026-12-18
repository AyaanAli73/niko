"""Deterministic sorting and relevance ranking for scoped file search matches."""

from __future__ import annotations

from dataclasses import replace

from jarvis_lite.tools.file_control.models import FileSearchMatch, SortOrder


def _relevance_rank(match: FileSearchMatch, query: str | None) -> tuple[int, int, float, str]:
    """Lower tuple sorts first: stronger filename match -> shallower depth -> newer mtime -> name."""
    name_cf = match.name.casefold()
    stem_cf = match.name.rsplit(".", 1)[0].casefold() if "." in match.name else name_cf
    if query:
        q_cf = query.casefold()
        if name_cf == q_cf or stem_cf == q_cf:
            tier = 0
        elif name_cf.startswith(q_cf) or stem_cf.startswith(q_cf):
            tier = 1
        elif q_cf in name_cf:
            tier = 2
        else:
            tier = 3
    else:
        tier = 0
    mtime_neg = -(match.modified_timestamp or 0.0)
    return (tier, match.depth, mtime_neg, name_cf)


def sort_and_index_matches(
    matches: list[FileSearchMatch],
    *,
    sort_by: SortOrder,
    query: str | None,
    limit: int,
) -> tuple[FileSearchMatch, ...]:
    """Sort candidates deterministically, slice to limit, and assign 1-based snapshot indices."""
    if sort_by == SortOrder.MODIFIED_DESC:
        ordered = sorted(
            matches,
            key=lambda m: (-(m.modified_timestamp or 0.0), m.name.casefold(), m.relative_path.casefold()),
        )
    elif sort_by == SortOrder.MODIFIED_ASC:
        ordered = sorted(
            matches,
            key=lambda m: ((m.modified_timestamp or 0.0), m.name.casefold(), m.relative_path.casefold()),
        )
    elif sort_by == SortOrder.NAME_ASC:
        ordered = sorted(
            matches,
            key=lambda m: (m.name.casefold(), m.depth, m.relative_path.casefold()),
        )
    elif sort_by == SortOrder.NAME_DESC:
        ordered = sorted(
            matches,
            key=lambda m: (m.name.casefold(), m.relative_path.casefold()),
            reverse=True,
        )
    elif sort_by == SortOrder.SIZE_DESC:
        ordered = sorted(
            matches,
            key=lambda m: (-(m.size_bytes if m.size_bytes is not None else -1), m.name.casefold()),
        )
    elif sort_by == SortOrder.SIZE_ASC:
        ordered = sorted(
            matches,
            key=lambda m: ((m.size_bytes if m.size_bytes is not None else 2**62), m.name.casefold()),
        )
    else:
        ordered = sorted(matches, key=lambda m: _relevance_rank(m, query))

    sliced = ordered[: max(0, limit)]
    return tuple(replace(item, index=idx) for idx, item in enumerate(sliced, start=1))
