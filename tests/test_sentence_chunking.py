"""Tests for Part 7.4 sentence-level speech chunking (EN/HI, protected tokens, negation)."""

from __future__ import annotations

from jarvis_lite.voice.playback.sentence_chunker import chunk_text_for_speech


def test_sentence_chunking_preserves_protected_tokens() -> None:
    text = (
        "Python 3.14.4 is installed on 192.168.1.1. "
        "Dr. Sharma saved Report.txt with 1.5 GB for ₹25.50 at example.com."
    )
    chunks, warnings = chunk_text_for_speech(text, preferred_chunk_chars=120, max_chunk_chars=260, max_chunks=8)
    assert len(chunks) == 2
    assert "3.14.4" in chunks[0][2]
    assert "192.168.1.1" in chunks[0][2]
    assert "Dr. Sharma" in chunks[1][2]
    assert "Report.txt" in chunks[1][2]
    assert "1.5 GB" in chunks[1][2]
    assert "₹25.50" in chunks[1][2]
    assert "example.com" in chunks[1][2]
    assert warnings == []


def test_sentence_chunking_hindi_danda_and_negation() -> None:
    text = "नमस्ते सर। क्रोम नहीं खोला गया है। कृपया पुष्टि करें।"
    chunks, _ = chunk_text_for_speech(text, preferred_chunk_chars=40, max_chunk_chars=120, max_chunks=8)
    assert len(chunks) == 3
    assert "नहीं" in chunks[1][2]


def test_sentence_chunking_long_clause_fallback_and_max_chunks_cap() -> None:
    long_text = ", ".join(f"clause number {idx} with several words" for idx in range(1, 25))
    chunks, warnings = chunk_text_for_speech(long_text, preferred_chunk_chars=50, max_chunk_chars=90, max_chunks=4)
    assert len(chunks) <= 4
    rejoined = " ".join(c[2] for c in chunks)
    assert "clause number 1" in rejoined
    if warnings:
        assert "max_chunks=4" in warnings[0]
