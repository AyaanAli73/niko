"""Tests for Part 7.4 bounded speech cache eligibility, key separation, LRU pinning, & prewarm."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.schema import VoiceTtsCacheConfig
from jarvis_lite.voice.cache.cache_policy import (
    compute_speech_cache_key,
    evaluate_cache_eligibility,
)
from jarvis_lite.voice.cache.speech_cache import SpeechCacheManager
from jarvis_lite.voice.synthesis import SpeechWaveform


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


def test_cache_eligibility_blocks_dynamic_private_and_sapi() -> None:
    cfg = VoiceTtsCacheConfig()
    assert evaluate_cache_eligibility("Certainly, sir.", config=cfg).eligible is True
    assert evaluate_cache_eligibility("ji sir.", config=cfg).eligible is True
    assert evaluate_cache_eligibility("Opening Report_2026.txt.", config=cfg).eligible is False
    assert evaluate_cache_eligibility("Certainly, sir.", privacy_status="REDACTED", config=cfg).eligible is False
    assert evaluate_cache_eligibility("Certainly, sir.", response_kind="CONFIRMATION_REQUIRED", config=cfg).eligible is False
    assert evaluate_cache_eligibility("Certainly, sir.", provider_id="windows_sapi", config=cfg).eligible is False


def test_cache_key_changes_with_voice_speed_and_language() -> None:
    k1 = compute_speech_cache_key(
        provider_id="kokoro_onnx",
        model_asset_digest="abc",
        voice_id="bm_george",
        language="en-gb",
        normalized_text="certainly, sir.",
        speech_speed=1.0,
    )
    k2 = compute_speech_cache_key(
        provider_id="kokoro_onnx",
        model_asset_digest="abc",
        voice_id="hm_omega",
        language="en-gb",
        normalized_text="certainly, sir.",
        speech_speed=1.0,
    )
    k3 = compute_speech_cache_key(
        provider_id="kokoro_onnx",
        model_asset_digest="abc",
        voice_id="bm_george",
        language="en-gb",
        normalized_text="certainly, sir.",
        speech_speed=1.2,
    )
    assert len({k1, k2, k3}) == 3


def test_lru_eviction_skips_pinned_entries_and_prewarm_never_plays(tmp_path: Path) -> None:
    cfg = VoiceTtsCacheConfig(memory_max_entries=2, memory_max_bytes=1024 * 1024, disk_enabled=False)
    cache = SpeechCacheManager(config=cfg, project_root=tmp_path)
    wf = _waveform()
    cache.put("k1", wf, static_phrase_key="certainly, sir.")
    cache.pin("k1")
    cache.put("k2", wf, static_phrase_key="understood, sir.")
    cache.put("k3", wf, static_phrase_key="ji sir.")

    # k1 was pinned so k2 must be evicted instead
    assert cache.get("k1") is not None
    assert cache.get("k2") is None
    assert cache.get("k3") is not None
    cache.unpin("k1")

    played_flag: list[str] = []

    def _synth(phrase: str, lang: str, voice_id: str, speed: float) -> SpeechWaveform:
        played_flag.append(phrase)
        return wf

    pre = cache.prewarm_phrases(
        phrases=["Certainly, sir.", "Dynamic non-allowlisted phrase"],
        synthesizer=_synth,
        provider_id="kokoro_onnx",
        model_digest="abc",
        voice_id="bm_george",
        language="en-gb",
        speed=1.0,
    )
    assert pre["warmed"] == 1
    assert played_flag == ["Certainly, sir."]
