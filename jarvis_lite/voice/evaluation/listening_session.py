"""Authorized human listening session manager (never fabricates ratings)."""

from __future__ import annotations

import statistics

from jarvis_lite.voice.evaluation.tts_models import ListeningRating


class ListeningSessionManager:
    """Collects explicit developer listening ratings with strict 1..5 anchor validation."""

    def __init__(self, *, listener_count: int = 0) -> None:
        self._listener_count = max(0, int(listener_count))
        self._ratings: list[ListeningRating] = []

    def add_rating(self, rating: ListeningRating) -> None:
        for dim_name, val in (
            ("intelligibility", rating.intelligibility),
            ("naturalness", rating.naturalness),
            ("pronunciation", rating.pronunciation),
            ("pacing", rating.pacing),
            ("clarity", rating.clarity),
        ):
            if not (1 <= int(val) <= 5):
                raise ValueError(f"Listening rating '{dim_name}' must be 1..5, got {val}.")
        self._ratings.append(rating)

    def summarize(self) -> dict[str, object]:
        if self._listener_count <= 0 or not self._ratings:
            return {
                "status": "VERIFICATION_PENDING",
                "listener_count": self._listener_count,
                "rated_samples": len(self._ratings),
                "avg_intelligibility": None,
                "avg_naturalness": None,
                "avg_pronunciation": None,
                "avg_pacing": None,
                "avg_clarity": None,
                "note": "No human listener ratings supplied; ratings are never fabricated.",
            }
        return {
            "status": "HUMAN_VERIFIED",
            "listener_count": self._listener_count,
            "rated_samples": len(self._ratings),
            "avg_intelligibility": round(statistics.mean(r.intelligibility for r in self._ratings), 2),
            "avg_naturalness": round(statistics.mean(r.naturalness for r in self._ratings), 2),
            "avg_pronunciation": round(statistics.mean(r.pronunciation for r in self._ratings), 2),
            "avg_pacing": round(statistics.mean(r.pacing for r in self._ratings), 2),
            "avg_clarity": round(statistics.mean(r.clarity for r in self._ratings), 2),
        }
