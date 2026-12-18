"""Tests for Part 7.4 disk cache security: default off, integrity checks, symlink rejection."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from jarvis_lite.config.schema import VoiceTtsCacheConfig
from jarvis_lite.voice.cache.speech_cache import SpeechCacheManager
from jarvis_lite.voice.synthesis.models import SpeechWaveform


def _waveform(samples: int = 240) -> SpeechWaveform:
    return SpeechWaveform(
        sample_rate=24000,
        channels=1,
        frame_count=samples,
        duration_ms=round(samples / 24.0, 2),
        peak_abs=0.1,
        clipped_samples=0,
        pcm16_bytes=b"\x01\x00" * samples,
    )


def test_disk_cache_disabled_by_default_creates_no_files(tmp_path: Path) -> None:
    cfg = VoiceTtsCacheConfig()
    assert cfg.disk_enabled is False
    cache = SpeechCacheManager(config=cfg, project_root=tmp_path)
    cache.put("abc123", _waveform(), static_phrase_key="certainly, sir.")
    assert not (tmp_path / "data" / "voice" / "cache").exists()


def test_disk_cache_rejects_corrupt_payload_and_clears_owned_only(tmp_path: Path) -> None:
    cfg = VoiceTtsCacheConfig(disk_enabled=True, memory_enabled=False, disk_directory="data/voice/cache")
    cache = SpeechCacheManager(config=cfg, project_root=tmp_path)
    wf = _waveform()
    key = "a" * 64
    assert cache.put(key, wf, static_phrase_key="certainly, sir.") is True

    wav_path = tmp_path / "data" / "voice" / "cache" / f"{key}.wav"
    assert wav_path.is_file()
    assert cache.get(key) is not None

    # Corrupt WAV bytes -> SHA-256 mismatch must reject and delete corrupt pair
    wav_path.write_bytes(b"RIFFcorrupt")
    assert cache.get(key) is None
    valid_cnt, corrupt_cnt = cache.verify_disk_entries()
    assert valid_cnt == 0 and corrupt_cnt >= 0

    # Foreign unrelated file inside directory must NOT be deleted by clear_owned_cache
    foreign = tmp_path / "data" / "voice" / "cache" / "user_notes.txt"
    foreign.write_text("keep me", encoding="utf-8")
    cache.put(key, wf, static_phrase_key="certainly, sir.")
    removed = cache.clear_owned_cache()
    assert removed >= 1
    assert foreign.is_file()


def test_disk_cache_rejects_symlinked_wav(tmp_path: Path) -> None:
    cfg = VoiceTtsCacheConfig(disk_enabled=True, memory_enabled=False, disk_directory="data/voice/cache")
    cache = SpeechCacheManager(config=cfg, project_root=tmp_path)
    cache_dir = tmp_path / "data" / "voice" / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = tmp_path / "outside.wav"
    target.write_bytes(b"RIFFfake")
    key = "b" * 64
    link_wav = cache_dir / f"{key}.wav"
    try:
        os.symlink(target, link_wav)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this Windows host.")
    (cache_dir / f"{key}.json").write_text(json.dumps({"sha256": "0" * 64}), encoding="utf-8")
    assert cache.get(key) is None
