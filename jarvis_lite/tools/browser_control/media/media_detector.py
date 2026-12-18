"""Media element discovery and ambiguity resolution on active managed browser pages."""

from __future__ import annotations

from jarvis_lite.tools.browser_control.backend import BackendMediaInspectionOutput
from jarvis_lite.tools.browser_control.media.errors import (
    MediaPlaybackError,
    MediaPlayerNotFoundError,
    MediaTargetAmbiguousError,
)
from jarvis_lite.tools.browser_control.media.models import (
    MediaPlayerKind,
    MediaState,
    sanitize_media_state,
)


def extract_media_candidates(inspection: BackendMediaInspectionOutput) -> tuple[MediaState, ...]:
    """Convert raw backend inspection into normalized MediaState snapshots."""
    title_fallback = inspection.player_title or inspection.page_title or None
    out: list[MediaState] = []
    for raw in inspection.elements:
        out.append(
            sanitize_media_state(
                raw,
                page_id=inspection.page_id,
                navigation_generation=inspection.navigation_generation,
                page_fullscreen=inspection.fullscreen_active,
                page_ad_playing=inspection.ad_playing,
                fallback_title=title_fallback,
            )
        )
    return tuple(out)


def resolve_primary_media_target(
    inspection: BackendMediaInspectionOutput,
    *,
    media_index: int | None = None,
    prefer_youtube: bool = True,
    allow_html5_fallback: bool = True,
    require_explicit_when_ambiguous: bool = True,
) -> tuple[MediaState, tuple[MediaState, ...]]:
    """Select the intended visible media target or fail clearly on missing/ambiguous targets."""
    all_states = extract_media_candidates(inspection)
    if not all_states:
        raise MediaPlayerNotFoundError(
            f"No video or audio player found on tab '{inspection.page_id}'.",
            error_code="MEDIA_PLAYER_NOT_FOUND",
        )

    if media_index is not None:
        if isinstance(media_index, bool) or not isinstance(media_index, int) or media_index < 0:
            raise MediaPlayerNotFoundError(
                f"Invalid media_index '{media_index}'.",
                error_code="MEDIA_PLAYER_NOT_FOUND",
            )
        for st in all_states:
            if st.media_index == media_index:
                if not allow_html5_fallback and st.player_kind != MediaPlayerKind.YOUTUBE:
                    raise MediaPlaybackError(
                        "HTML5 fallback media control is disabled by configuration.",
                        error_code="MEDIA_UNSUPPORTED_PLAYER",
                    )
                return st, all_states
        raise MediaPlayerNotFoundError(
            f"Media element index {media_index} not found on tab '{inspection.page_id}'.",
            error_code="MEDIA_PLAYER_NOT_FOUND",
        )

    if inspection.ad_playing:
        yt_cands = [s for s in all_states if s.player_kind == MediaPlayerKind.YOUTUBE]
        primary = yt_cands[0] if yt_cands else all_states[0]
        return primary, all_states

    # Filter out hidden zero-size / decorative / ad background elements
    eligible = [
        s
        for s in all_states
        if s.visible and not s.ad_playing and (s.error is None or len(all_states) == 1)
    ]
    if not eligible:
        raise MediaPlayerNotFoundError(
            f"No visible active media player found on tab '{inspection.page_id}' (found {len(all_states)} hidden/inactive element(s)).",
            error_code="MEDIA_PLAYER_NOT_FOUND",
        )

    if prefer_youtube:
        yt = [s for s in eligible if s.player_kind == MediaPlayerKind.YOUTUBE]
        if len(yt) == 1:
            return yt[0], all_states
        if len(yt) > 1:
            eligible = yt

    if not allow_html5_fallback:
        non_yt = [s for s in eligible if s.player_kind != MediaPlayerKind.YOUTUBE]
        if len(non_yt) == len(eligible):
            raise MediaPlaybackError(
                "Only generic HTML5 media found and allow_html5_fallback is false.",
                error_code="MEDIA_UNSUPPORTED_PLAYER",
            )

    if len(eligible) == 1:
        return eligible[0], all_states

    # Multiple visible eligible players: pick currently playing if unique, else reject ambiguous
    playing = [s for s in eligible if not s.paused and not s.ended]
    if len(playing) == 1 and not require_explicit_when_ambiguous:
        return playing[0], all_states

    if require_explicit_when_ambiguous:
        desc = ", ".join(
            f"index={s.media_index} ({s.media_type.value.lower()}, {s.width}x{s.height})"
            for s in eligible[:4]
        )
        raise MediaTargetAmbiguousError(
            f"Multiple visible media players found ({desc}); specify media_index.",
            error_code="MEDIA_TARGET_AMBIGUOUS",
        )

    # Non-strict deterministic preference: playing > largest visible area
    ranked = sorted(eligible, key=lambda s: (not s.paused, s.width * s.height), reverse=True)
    return ranked[0], all_states
