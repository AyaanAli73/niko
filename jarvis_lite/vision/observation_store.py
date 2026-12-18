"""Session-local in-memory observation storage with strict TTL, count, and byte bounds."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone

from jarvis_lite.vision.models import ObservationStatus, WindowObservation


def _is_expired(expires_at: str) -> bool:
    if not expires_at:
        return True
    try:
        dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        return datetime.now(timezone.utc) >= dt
    except ValueError:
        return True


class SessionObservationStore:
    """Holds bounded, ephemeral screen observations per session (never persisted to disk)."""

    def __init__(
        self,
        *,
        max_observations_per_session: int = 3,
        max_cached_bytes: int = 524288,
    ) -> None:
        self._max_obs = max(1, int(max_observations_per_session))
        self._max_bytes = max(4096, int(max_cached_bytes))
        self._lock = threading.RLock()
        self._by_session: dict[str, list[tuple[WindowObservation, int]]] = {}
        self._total_bytes = 0

    def put(self, obs: WindowObservation) -> None:
        if obs.status not in {ObservationStatus.OBSERVED, ObservationStatus.PARTIALLY_OBSERVED}:
            return
        size = len(json.dumps(obs.to_safe_dict(), ensure_ascii=False).encode("utf-8"))
        if size > self._max_bytes:
            return
        with self._lock:
            self._prune_expired_locked()
            bucket = self._by_session.setdefault(obs.session_id, [])
            while len(bucket) >= self._max_obs:
                _, old_sz = bucket.pop(0)
                self._total_bytes = max(0, self._total_bytes - old_sz)
            while self._total_bytes + size > self._max_bytes and self._by_session:
                evicted = False
                for sid, lst in list(self._by_session.items()):
                    if lst:
                        _, old_sz = lst.pop(0)
                        self._total_bytes = max(0, self._total_bytes - old_sz)
                        if not lst:
                            self._by_session.pop(sid, None)
                        evicted = True
                        break
                if not evicted:
                    break
            bucket.append((obs, size))
            self._total_bytes += size

    def _prune_expired_locked(self) -> None:
        for sid, lst in list(self._by_session.items()):
            kept: list[tuple[WindowObservation, int]] = []
            for obs, sz in lst:
                if _is_expired(obs.expires_at):
                    self._total_bytes = max(0, self._total_bytes - sz)
                else:
                    kept.append((obs, sz))
            if kept:
                self._by_session[sid] = kept
            else:
                self._by_session.pop(sid, None)

    def get_latest(self, session_id: str) -> WindowObservation | None:
        with self._lock:
            self._prune_expired_locked()
            lst = self._by_session.get(session_id)
            if not lst:
                return None
            return lst[-1][0]

    def clear_session(self, session_id: str) -> int:
        with self._lock:
            lst = self._by_session.pop(session_id, [])
            removed_bytes = sum(sz for _, sz in lst)
            self._total_bytes = max(0, self._total_bytes - removed_bytes)
            return len(lst)

    def clear_all(self) -> int:
        with self._lock:
            cnt = sum(len(lst) for lst in self._by_session.values())
            self._by_session.clear()
            self._total_bytes = 0
            return cnt

    def stats(self) -> dict[str, int]:
        with self._lock:
            self._prune_expired_locked()
            return {
                "sessions": len(self._by_session),
                "observations": sum(len(v) for v in self._by_session.values()),
                "cached_bytes": self._total_bytes,
                "max_cached_bytes": self._max_bytes,
            }
