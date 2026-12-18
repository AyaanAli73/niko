"""Tests for Part 7.5 human listening session validation (zero fabricated ratings)."""

from __future__ import annotations

import pytest

from jarvis_lite.voice.evaluation.listening_session import ListeningSessionManager
from jarvis_lite.voice.evaluation.tts_models import ListeningRating


def test_listening_session_reports_pending_without_human_ratings() -> None:
    sess = ListeningSessionManager(listener_count=0)
    summary = sess.summarize()
    assert summary["status"] == "VERIFICATION_PENDING"
    assert summary["listener_count"] == 0
    assert summary["avg_intelligibility"] is None


def test_listening_session_validates_rating_bounds_and_averages() -> None:
    sess = ListeningSessionManager(listener_count=1)
    with pytest.raises(ValueError):
        sess.add_rating(
            ListeningRating("en_01", "kokoro_onnx", "bm_george", 1.0, "english_dominant", 6, 4, 4, 4, 4)
        )
    sess.add_rating(
        ListeningRating("en_01", "kokoro_onnx", "bm_george", 1.0, "english_dominant", 5, 4, 5, 4, 5, heard_summary="Jarvis ready")
    )
    summary = sess.summarize()
    assert summary["status"] == "HUMAN_VERIFIED"
    assert summary["avg_intelligibility"] == 5.0
    assert summary["avg_naturalness"] == 4.0
