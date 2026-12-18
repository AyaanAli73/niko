"""Bounded two-tier LRU speech cache with optional integrity-verified disk persistence."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import threading
import time
import uuid
import wave
from collections import OrderedDict
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import VoiceTtsCacheConfig
from jarvis_lite.voice.cache.models import SpeechCacheEntry, SpeechCacheStats
from jarvis_lite.voice.synthesis.models import SpeechWaveform
from jarvis_lite.voice.synthesis.waveform_validation import validate_pcm16_waveform


def _is_safe_owned_file(path: Path, root: Path) -> bool:
    try:
        res = path.resolve()
        if not res.is_relative_to(root.resolve()):
            return False
        st = os.lstat(res)
        if stat.S_ISLNK(st.st_mode):
            return False
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400):
            return False
        return stat.S_ISREG(st.st_mode)
    except OSError:
        return False


class SpeechCacheManager:
    """LRU Tier-1 RAM cache + optional Tier-2 verified PCM WAV disk cache (disabled by default)."""

    def __init__(self, *, config: VoiceTtsCacheConfig, project_root: Path) -> None:
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._disk_dir = (self._project_root / config.disk_directory).resolve()
        if not self._disk_dir.is_relative_to(self._project_root):
            raise ValueError("Speech cache directory must stay inside project workspace.")
        self._lock = threading.RLock()
        self._mem: OrderedDict[str, SpeechCacheEntry] = OrderedDict()
        self._mem_bytes = 0
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._corrupt = 0

    def _evict_memory_if_needed(self, incoming_bytes: int) -> None:
        max_e = int(self._config.memory_max_entries)
        max_b = int(self._config.memory_max_bytes)
        if incoming_bytes > max_b:
            return
        while (len(self._mem) >= max_e or (self._mem_bytes + incoming_bytes) > max_b) and self._mem:
            evicted = False
            for k in list(self._mem.keys()):
                ent = self._mem[k]
                if ent.in_use_count > 0:
                    continue
                self._mem.pop(k)
                self._mem_bytes = max(0, self._mem_bytes - ent.byte_size)
                self._evictions += 1
                evicted = True
                break
            if not evicted:
                break

    def _evict_disk_if_needed(self, incoming_bytes: int) -> bool:
        if not self._disk_dir.is_dir():
            return incoming_bytes <= int(self._config.disk_max_bytes)
        max_e = int(self._config.disk_max_entries)
        max_b = int(self._config.disk_max_bytes)
        if incoming_bytes > max_b:
            return False
        wavs: list[tuple[float, Path, int]] = []
        total_b = 0
        for p in self._disk_dir.iterdir():
            if p.suffix.lower() == ".wav" and _is_safe_owned_file(p, self._disk_dir):
                sz = p.stat().st_size
                total_b += sz
                wavs.append((p.stat().st_mtime, p, sz))
        wavs.sort(key=lambda t: t[0])
        while wavs and (len(wavs) >= max_e or (total_b + incoming_bytes) > max_b):
            _, wp, sz = wavs.pop(0)
            key = wp.stem
            if key in self._mem and self._mem[key].in_use_count > 0:
                continue
            mp = self._disk_dir / f"{key}.meta.json"
            for f in (wp, mp):
                try:
                    if f.exists() and _is_safe_owned_file(f, self._disk_dir):
                        f.unlink()
                except OSError:
                    pass
            total_b = max(0, total_b - sz)
            self._evictions += 1
        return (total_b + incoming_bytes) <= max_b

    def _read_disk_entry(self, key_hex: str) -> SpeechCacheEntry | None:
        if not self._config.disk_enabled or not self._disk_dir.is_dir():
            return None
        wav_p = self._disk_dir / f"{key_hex}.wav"
        meta_p = self._disk_dir / f"{key_hex}.meta.json"
        if not wav_p.is_file() or not meta_p.is_file():
            return None
        if not (_is_safe_owned_file(wav_p, self._disk_dir) and _is_safe_owned_file(meta_p, self._disk_dir)):
            self._corrupt += 1
            return None
        try:
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            if str(meta.get("cache_key", "")) != key_hex:
                raise ValueError("Cache key mismatch in metadata.")
            with wave.open(str(wav_p), "rb") as wf:
                ch = wf.getnchannels()
                sw = wf.getsampwidth()
                sr = wf.getframerate()
                nframes = wf.getnframes()
                pcm = wf.readframes(nframes)
            if ch != 1 or sw != 2:
                raise ValueError("Invalid cached WAV channel/sample width.")
            if int(meta.get("frame_count", -1)) != nframes:
                raise ValueError("Frame count mismatch against metadata.")
            digest = hashlib.sha256(pcm).hexdigest()
            if str(meta.get("payload_sha256", "")) != digest:
                raise ValueError("PCM payload SHA-256 verification failed.")
            waveform = validate_pcm16_waveform(pcm, sample_rate=sr, channels=1, max_seconds=15.0)
            now = time.monotonic()
            return SpeechCacheEntry(
                key_hex=key_hex,
                waveform=waveform,
                payload_sha256=digest,
                byte_size=len(pcm),
                created_monotonic=now,
                last_accessed_monotonic=now,
                static_phrase_key=str(meta.get("static_phrase_key", "")),
            )
        except Exception:  # noqa: BLE001
            self._corrupt += 1
            for f in (wav_p, meta_p):
                try:
                    if f.exists() and _is_safe_owned_file(f, self._disk_dir):
                        f.unlink()
                except OSError:
                    pass
            return None

    def get(self, key_hex: str) -> SpeechWaveform | None:
        with self._lock:
            if self._config.memory_enabled and key_hex in self._mem:
                ent = self._mem.pop(key_hex)
                now = time.monotonic()
                updated = SpeechCacheEntry(
                    key_hex=ent.key_hex,
                    waveform=ent.waveform,
                    payload_sha256=ent.payload_sha256,
                    byte_size=ent.byte_size,
                    created_monotonic=ent.created_monotonic,
                    last_accessed_monotonic=now,
                    static_phrase_key=ent.static_phrase_key,
                    in_use_count=ent.in_use_count,
                )
                self._mem[key_hex] = updated
                self._hits += 1
                return updated.waveform

            disk_ent = self._read_disk_entry(key_hex)
            if disk_ent is not None:
                if self._config.memory_enabled:
                    self._evict_memory_if_needed(disk_ent.byte_size)
                    if disk_ent.byte_size <= int(self._config.memory_max_bytes):
                        self._mem[key_hex] = disk_ent
                        self._mem_bytes += disk_ent.byte_size
                self._hits += 1
                return disk_ent.waveform

            self._misses += 1
            return None

    def put(self, key_hex: str, waveform: SpeechWaveform, *, static_phrase_key: str = "") -> bool:
        if not key_hex or waveform is None:
            return False
        pcm = waveform.pcm16_bytes
        digest = hashlib.sha256(pcm).hexdigest()
        now = time.monotonic()
        with self._lock:
            stored = False
            if self._config.memory_enabled and len(pcm) <= int(self._config.memory_max_bytes):
                if key_hex in self._mem:
                    old = self._mem.pop(key_hex)
                    self._mem_bytes = max(0, self._mem_bytes - old.byte_size)
                self._evict_memory_if_needed(len(pcm))
                self._mem[key_hex] = SpeechCacheEntry(
                    key_hex=key_hex,
                    waveform=waveform,
                    payload_sha256=digest,
                    byte_size=len(pcm),
                    created_monotonic=now,
                    last_accessed_monotonic=now,
                    static_phrase_key=static_phrase_key,
                )
                self._mem_bytes += len(pcm)
                stored = True

            if self._config.disk_enabled and len(pcm) <= int(self._config.disk_max_bytes):
                self._disk_dir.mkdir(parents=True, exist_ok=True)
                if self._evict_disk_if_needed(len(pcm) + 512):
                    wav_p = self._disk_dir / f"{key_hex}.wav"
                    meta_p = self._disk_dir / f"{key_hex}.meta.json"
                    tmp_w = self._disk_dir / f"{key_hex}.{uuid.uuid4().hex[:8]}.wav.tmp"
                    tmp_m = self._disk_dir / f"{key_hex}.{uuid.uuid4().hex[:8]}.meta.tmp"
                    try:
                        with wave.open(str(tmp_w), "wb") as wf:
                            wf.setnchannels(1)
                            wf.setsampwidth(2)
                            wf.setframerate(waveform.sample_rate)
                            wf.writeframes(pcm)
                        tmp_m.write_text(
                            json.dumps(
                                {
                                    "schema_version": 1,
                                    "cache_key": key_hex,
                                    "payload_sha256": digest,
                                    "frame_count": waveform.frame_count,
                                    "sample_rate": waveform.sample_rate,
                                    "duration_ms": round(waveform.duration_ms, 2),
                                    "static_phrase_key": static_phrase_key,
                                },
                                indent=2,
                            ),
                            encoding="utf-8",
                        )
                        os.replace(tmp_w, wav_p)
                        os.replace(tmp_m, meta_p)
                        stored = True
                    except Exception:  # noqa: BLE001
                        for t in (tmp_w, tmp_m):
                            if t.exists():
                                try:
                                    t.unlink()
                                except OSError:
                                    pass
            return stored

    def pin(self, key_hex: str) -> None:
        with self._lock:
            if key_hex in self._mem:
                e = self._mem[key_hex]
                self._mem[key_hex] = SpeechCacheEntry(
                    key_hex=e.key_hex,
                    waveform=e.waveform,
                    payload_sha256=e.payload_sha256,
                    byte_size=e.byte_size,
                    created_monotonic=e.created_monotonic,
                    last_accessed_monotonic=e.last_accessed_monotonic,
                    static_phrase_key=e.static_phrase_key,
                    in_use_count=e.in_use_count + 1,
                )

    def unpin(self, key_hex: str) -> None:
        with self._lock:
            if key_hex in self._mem:
                e = self._mem[key_hex]
                self._mem[key_hex] = SpeechCacheEntry(
                    key_hex=e.key_hex,
                    waveform=e.waveform,
                    payload_sha256=e.payload_sha256,
                    byte_size=e.byte_size,
                    created_monotonic=e.created_monotonic,
                    last_accessed_monotonic=e.last_accessed_monotonic,
                    static_phrase_key=e.static_phrase_key,
                    in_use_count=max(0, e.in_use_count - 1),
                )

    def clear_owned_cache(self) -> int:
        removed = 0
        with self._lock:
            removed += len(self._mem)
            self._mem.clear()
            self._mem_bytes = 0
            if self._disk_dir.is_dir():
                for p in list(self._disk_dir.iterdir()):
                    if p.suffix.lower() in {".wav", ".json", ".tmp"} and _is_safe_owned_file(p, self._disk_dir):
                        try:
                            p.unlink()
                            removed += 1
                        except OSError:
                            pass
        return removed

    def verify_disk_entries(self) -> tuple[int, int]:
        """Verify all disk cache entries non-destructively (removing corrupt ones); return (valid, corrupt)."""
        valid = 0
        corrupt = 0
        with self._lock:
            if not self._disk_dir.is_dir():
                return 0, 0
            for p in list(self._disk_dir.iterdir()):
                if p.suffix.lower() == ".wav":
                    ent = self._read_disk_entry(p.stem)
                    if ent is not None:
                        valid += 1
                    else:
                        corrupt += 1
        return valid, corrupt

    def stats(self) -> SpeechCacheStats:
        with self._lock:
            d_entries = 0
            d_bytes = 0
            if self._disk_dir.is_dir():
                for p in self._disk_dir.iterdir():
                    if p.suffix.lower() == ".wav" and _is_safe_owned_file(p, self._disk_dir):
                        d_entries += 1
                        d_bytes += p.stat().st_size
            return SpeechCacheStats(
                memory_enabled=self._config.memory_enabled,
                disk_enabled=self._config.disk_enabled,
                memory_entries=len(self._mem),
                memory_bytes=self._mem_bytes,
                memory_max_entries=self._config.memory_max_entries,
                memory_max_bytes=self._config.memory_max_bytes,
                disk_entries=d_entries,
                disk_bytes=d_bytes,
                disk_max_entries=self._config.disk_max_entries,
                disk_max_bytes=self._config.disk_max_bytes,
                hits=self._hits,
                misses=self._misses,
                evictions=self._evictions,
                corrupt_rejections=self._corrupt,
            )

    def prewarm_phrases(
        self,
        *,
        phrases: list[str],
        synthesizer: Any,
        provider_id: str,
        model_digest: str,
        voice_id: str,
        language: str,
        speed: float,
        cancel_token: Any = None,
    ) -> dict[str, Any]:
        """Explicitly prewarm bounded static phrases without playing audio."""
        from jarvis_lite.voice.cache.cache_policy import (
            compute_speech_cache_key,
            evaluate_cache_eligibility,
        )
        from jarvis_lite.voice.capture_session import is_cancel_triggered

        limit = min(len(phrases), int(self._config.maximum_prewarm_phrases))
        warmed = 0
        skipped = 0
        for txt in phrases[:limit]:
            if is_cancel_triggered(cancel_token):
                break
            dec = evaluate_cache_eligibility(txt, provider_id=provider_id, config=self._config)
            if not dec.eligible:
                skipped += 1
                continue
            key = compute_speech_cache_key(
                provider_id=provider_id,
                model_asset_digest=model_digest,
                voice_id=voice_id,
                language=language,
                normalized_text=txt,
                speech_speed=speed,
            )
            if self.get(key) is not None:
                warmed += 1
                continue
            wf = synthesizer(txt, language, voice_id, speed)
            if wf is not None and self.put(key, wf, static_phrase_key=dec.static_phrase_key):
                warmed += 1
            else:
                skipped += 1
        return {"requested": limit, "warmed": warmed, "skipped": skipped}
