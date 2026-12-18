"""Typed data contracts for HTML5 and YouTube browser media inspection and control."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def finite_or_none(value: Any, *, default: float | None = None) -> float | None:
    """Convert raw numeric media field safely, rejecting NaN and +/-Infinity."""
    if value is None or isinstance(value, bool):
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(num):
        return default
    return round(num, 4)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MediaType(str, Enum):
    VIDEO = "VIDEO"
    AUDIO = "AUDIO"
    UNKNOWN = "UNKNOWN"


class PlaybackState(str, Enum):
    PLAYING = "PLAYING"
    PAUSED = "PAUSED"
    ENDED = "ENDED"
    BUFFERING = "BUFFERING"
    IDLE = "IDLE"
    AD_PLAYING = "AD_PLAYING"
    UNAVAILABLE = "UNAVAILABLE"
    UNKNOWN = "UNKNOWN"


class MediaPlayerKind(str, Enum):
    YOUTUBE = "YOUTUBE"
    HTML5_VIDEO = "HTML5_VIDEO"
    HTML5_AUDIO = "HTML5_AUDIO"
    UNKNOWN = "UNKNOWN"


class MediaOperationStatus(str, Enum):
    SUCCESS = "SUCCESS"
    DRY_RUN = "DRY_RUN"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    PARTIAL = "PARTIAL"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"


class MediaVerificationLevel(str, Enum):
    PLAYBACK_VERIFIED = "PLAYBACK_VERIFIED"
    STATE_CHANGED_ONLY = "STATE_CHANGED_ONLY"
    OBSERVED_ONLY = "OBSERVED_ONLY"
    UNVERIFIED = "UNVERIFIED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class MediaState:
    """Observed finite-safe snapshot of a single HTML5 or YouTube media element."""

    page_id: str
    navigation_generation: int
    media_index: int
    player_kind: MediaPlayerKind
    media_type: MediaType
    playback_state: PlaybackState
    paused: bool
    ended: bool
    seeking: bool
    ready_state: int
    network_state: int
    current_time_seconds: float
    duration_seconds: float | None
    playback_rate: float
    volume_percent: int
    muted: bool
    fullscreen: bool
    width: int
    height: int
    visible: bool
    ad_playing: bool
    src_host: str | None = None
    title: str | None = None
    error: str | None = None
    observed_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["player_kind"] = self.player_kind.value
        d["media_type"] = self.media_type.value
        d["playback_state"] = self.playback_state.value
        return d


def derive_playback_state(
    *,
    paused: bool,
    ended: bool,
    seeking: bool,
    ready_state: int,
    has_source: bool,
    ad_playing: bool,
    error: str | None,
) -> PlaybackState:
    if error:
        return PlaybackState.UNAVAILABLE
    if ad_playing:
        return PlaybackState.AD_PLAYING
    if ended:
        return PlaybackState.ENDED
    if not has_source and paused and ready_state == 0:
        return PlaybackState.IDLE
    if not paused:
        if ready_state < 3 or seeking:
            return PlaybackState.BUFFERING
        return PlaybackState.PLAYING
    return PlaybackState.PAUSED


def sanitize_media_state(
    raw: dict[str, Any],
    *,
    page_id: str,
    navigation_generation: int,
    page_fullscreen: bool = False,
    page_ad_playing: bool = False,
    fallback_title: str | None = None,
    observed_at: str | None = None,
) -> MediaState:
    """Build a finite, PII/token-safe MediaState from raw backend element inspection."""
    tag = str(raw.get("tag_name") or "").lower()
    in_yt = bool(raw.get("in_youtube_player", False))
    media_type = (
        MediaType.VIDEO if tag == "video" else (MediaType.AUDIO if tag == "audio" else MediaType.UNKNOWN)
    )
    if in_yt:
        player_kind = MediaPlayerKind.YOUTUBE
    elif media_type == MediaType.VIDEO:
        player_kind = MediaPlayerKind.HTML5_VIDEO
    elif media_type == MediaType.AUDIO:
        player_kind = MediaPlayerKind.HTML5_AUDIO
    else:
        player_kind = MediaPlayerKind.UNKNOWN

    paused = bool(raw.get("paused", True))
    ended = bool(raw.get("ended", False))
    seeking = bool(raw.get("seeking", False))
    ready_state = int(raw.get("ready_state") or 0)
    network_state = int(raw.get("network_state") or 0)
    cur_t = finite_or_none(raw.get("current_time_seconds"), default=0.0) or 0.0
    if cur_t < 0:
        cur_t = 0.0
    dur = finite_or_none(raw.get("duration_seconds"), default=None)
    if dur is not None and dur < 0:
        dur = None
    rate = finite_or_none(raw.get("playback_rate"), default=1.0) or 1.0
    vol_raw = finite_or_none(raw.get("volume_percent"), default=100.0)
    vol_pct = max(0, min(100, int(round(vol_raw if vol_raw is not None else 100.0))))
    muted = bool(raw.get("muted", False))
    fullscreen = bool(raw.get("fullscreen", False) or page_fullscreen)
    ad_playing = bool(raw.get("in_ad_container", False) or page_ad_playing)
    err_str = str(raw.get("error")) if raw.get("error") else None
    has_source = bool(raw.get("has_source", True))

    pstate = derive_playback_state(
        paused=paused,
        ended=ended,
        seeking=seeking,
        ready_state=ready_state,
        has_source=has_source,
        ad_playing=ad_playing,
        error=err_str,
    )
    return MediaState(
        page_id=page_id,
        navigation_generation=navigation_generation,
        media_index=int(raw.get("index") or 0),
        player_kind=player_kind,
        media_type=media_type,
        playback_state=pstate,
        paused=paused,
        ended=ended,
        seeking=seeking,
        ready_state=ready_state,
        network_state=network_state,
        current_time_seconds=cur_t,
        duration_seconds=dur,
        playback_rate=rate,
        volume_percent=vol_pct,
        muted=muted,
        fullscreen=fullscreen,
        width=max(0, int(raw.get("width") or 0)),
        height=max(0, int(raw.get("height") or 0)),
        visible=bool(raw.get("visible", False)),
        ad_playing=ad_playing,
        src_host=raw.get("src_host"),
        title=(raw.get("title") or fallback_title),
        error=err_str,
        observed_at=observed_at or _utc_now_iso(),
    )


@dataclass(frozen=True)
class MediaActionResult:
    """Canonical result for browser media inspection and control operations."""

    status: MediaOperationStatus
    verification_level: MediaVerificationLevel
    operation: str
    session_id: str | None
    page_id: str | None
    navigation_generation: int
    player_count: int
    previous_state: MediaState | None = None
    current_state: MediaState | None = None
    candidates: tuple[MediaState, ...] = ()
    progress_delta_seconds: float | None = None
    observed_progress: bool = False
    control_method: str | None = None
    error_code: str | None = None
    message: str = ""
    warnings: tuple[str, ...] = ()
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "verification_level": self.verification_level.value,
            "operation": self.operation,
            "session_id": self.session_id,
            "page_id": self.page_id,
            "navigation_generation": self.navigation_generation,
            "player_count": self.player_count,
            "previous_state": self.previous_state.to_dict() if self.previous_state else None,
            "current_state": self.current_state.to_dict() if self.current_state else None,
            "candidates": [c.to_dict() for c in self.candidates],
            "progress_delta_seconds": self.progress_delta_seconds,
            "observed_progress": self.observed_progress,
            "control_method": self.control_method,
            "error_code": self.error_code,
            "message": self.message,
            "warnings": list(self.warnings),
            "duration_ms": self.duration_ms,
        }
