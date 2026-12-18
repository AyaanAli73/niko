"""Bounded priority async speech scheduler with lookahead prefetch, caching, & interruption."""

from __future__ import annotations

import heapq
import threading
import time
import uuid
from concurrent.futures import Future
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.cache import (
    SpeechCacheManager,
    compute_speech_cache_key,
    evaluate_cache_eligibility,
)
from jarvis_lite.voice.capture_session import is_cancel_triggered
from jarvis_lite.voice.playback.microphone_coordinator import MicrophoneCoordinator
from jarvis_lite.voice.playback.models import (
    InterruptionOutcome,
    SpeechChunk,
    SpeechJob,
    SpeechLifecycleState,
    SpeechPlaybackResult,
    SpeechPriority,
)
from jarvis_lite.voice.playback.sentence_chunker import chunk_text_for_speech
from jarvis_lite.voice.speaker import SpeakerController
from jarvis_lite.voice.synthesis.models import SpeechRequest, SpeechWaveform


@dataclass(frozen=True)
class _PreparedChunk:
    job: SpeechJob
    chunk: SpeechChunk
    waveform: SpeechWaveform | None
    byte_size: int
    provider_id: str
    from_cache: bool
    error_code: str | None = None
    error_message: str = ""


@dataclass
class _ActiveJobState:
    job: SpeechJob
    future: Future[SpeechPlaybackResult]
    cancel_event: threading.Event
    total_chunks: int
    synthesized_chunks: int = 0
    cache_hits: int = 0
    completed_chunks: int = 0
    partially_played_chunk: int | None = None
    first_audio_ms: float | None = None
    started_monotonic: float = 0.0
    actual_provider: str = ""
    warnings: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.warnings is None:
            self.warnings = []


def _is_job_expired(job: SpeechJob) -> bool:
    if not job.expires_at:
        return False
    try:
        dt = datetime.fromisoformat(job.expires_at.replace("Z", "+00:00"))
        return datetime.now(timezone.utc) >= dt
    except ValueError:
        return False


class AsyncSpeechScheduler:
    """Single-synthesis / single-playback async scheduler with bounded queues & prefetch."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        synthesizer_fn: Callable[[SpeechRequest], Any],
        speaker: SpeakerController,
        cache: SpeechCacheManager,
        mic_coordinator: MicrophoneCoordinator,
        config_fingerprint_fn: Callable[[], str],
        cancel_provider_fn: Callable[[], bool] | None = None,
        model_digest_fn: Callable[[], str] | None = None,
    ) -> None:
        self._config = config
        self._synthesizer_fn = synthesizer_fn
        self._speaker = speaker
        self._cache = cache
        self._mic = mic_coordinator
        self._config_fingerprint_fn = config_fingerprint_fn
        self._cancel_provider_fn = cancel_provider_fn
        self._model_digest_fn = model_digest_fn or (lambda: "default")

        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._ready_cond = threading.Condition(self._lock)
        self._pending_heap: list[tuple[int, int, str]] = []
        self._jobs: dict[str, _ActiveJobState] = {}
        self._ready_chunks: list[_PreparedChunk] = []
        self._ready_bytes = 0
        self._seq_counter = 0
        self._active_generation = 1
        self._synth_state = SpeechLifecycleState.IDLE
        self._play_state = SpeechLifecycleState.IDLE
        self._current_synth_job_id: str | None = None
        self._current_play_job_id: str | None = None
        self._shutdown_flag = False
        self._synth_thread: threading.Thread | None = None
        self._play_thread: threading.Thread | None = None

    def _ensure_workers(self) -> None:
        with self._lock:
            if self._shutdown_flag:
                return
            if self._synth_thread is None or not self._synth_thread.is_alive():
                self._synth_thread = threading.Thread(
                    target=self._synthesis_loop,
                    name="jarvis-tts-synth",
                    daemon=True,
                )
                self._synth_thread.start()
            if self._play_thread is None or not self._play_thread.is_alive():
                self._play_thread = threading.Thread(
                    target=self._playback_loop,
                    name="jarvis-tts-play",
                    daemon=True,
                )
                self._play_thread.start()

    @property
    def active_generation(self) -> int:
        with self._lock:
            return self._active_generation

    def bump_generation(self) -> int:
        with self._lock:
            self._active_generation += 1
            return self._active_generation

    def _is_job_valid(self, st: _ActiveJobState) -> tuple[bool, str]:
        job = st.job
        if self._shutdown_flag:
            return False, "Scheduler shutting down."
        if st.cancel_event.is_set() or is_cancel_triggered(job.cancellation_reference):
            return False, "Cancelled by token or stop command."
        if job.request_generation != self._active_generation:
            return False, "Superseded by newer response generation."
        if _is_job_expired(job):
            return False, "Expired before speech delivery."
        if (
            self._config.voice.tts.queue.discard_stale_responses
            and job.configuration_fingerprint
            and job.configuration_fingerprint != self._config_fingerprint_fn()
        ):
            return False, "Stale configuration fingerprint."
        return True, ""

    def submit_text(
        self,
        *,
        text: str,
        request_id: str = "",
        response_id: str = "",
        session_id: str = "",
        response_kind: str = "VERIFIED_SUCCESS",
        language: str = "en-gb",
        personality_id: str = "classic_jarvis",
        voice_preset_id: str = "",
        voice_id: str = "",
        provider_preference: str = "auto",
        speed: float = 1.0,
        priority: SpeechPriority = SpeechPriority.FINAL_RESULT,
        expires_at: str | None = None,
        privacy_classification: str = "CLEAR",
        cancel_token: Any = None,
        allow_cache: bool = True,
        play_audio: bool = True,
    ) -> Future[SpeechPlaybackResult]:
        q_cfg = self._config.voice.tts.queue
        fut: Future[SpeechPlaybackResult] = Future()
        job_id = f"sjob_{uuid.uuid4().hex[:10]}"

        with self._lock:
            if self._shutdown_flag:
                fut.set_result(
                    SpeechPlaybackResult(
                        job_id=job_id,
                        status=SpeechLifecycleState.SHUTTING_DOWN,
                        error_code="TTS_SHUTTING_DOWN",
                    )
                )
                return fut

            raw_chunks, chunk_warnings = chunk_text_for_speech(
                text,
                preferred_chunk_chars=q_cfg.preferred_chunk_characters,
                max_chunk_chars=q_cfg.maximum_chunk_characters,
                max_chunks=q_cfg.maximum_chunks_per_job,
            )
            if not raw_chunks:
                fut.set_result(
                    SpeechPlaybackResult(
                        job_id=job_id,
                        status=SpeechLifecycleState.FAILED,
                        error_code="TTS_SYNTHESIS_FAILED",
                    )
                )
                return fut

            # Enforce pending job limit cleanly (preempt lower priority if allowed)
            pending_count = sum(1 for k in self._pending_heap if k[2] in self._jobs)
            if pending_count >= q_cfg.maximum_pending_jobs:
                if q_cfg.allow_priority_preemption and self._pending_heap:
                    # Find lowest-priority (highest numeric priority) queued item
                    worst = max(self._pending_heap, key=lambda x: (x[0], x[1]))
                    if worst[0] > int(priority):
                        self._pending_heap.remove(worst)
                        heapq.heapify(self._pending_heap)
                        dropped = self._jobs.pop(worst[2], None)
                        if dropped is not None and not dropped.future.done():
                            dropped.cancel_event.set()
                            dropped.future.set_result(
                                SpeechPlaybackResult(
                                    job_id=dropped.job.job_id,
                                    status=SpeechLifecycleState.CANCELLED,
                                    total_chunks=dropped.total_chunks,
                                    cancellation_status="PREEMPTED",
                                )
                            )
                    else:
                        fut.set_result(
                            SpeechPlaybackResult(
                                job_id=job_id,
                                status=SpeechLifecycleState.FAILED,
                                error_code="TTS_RESOURCE_BLOCKED",
                                warnings=("Speech queue full; response retained as text.",),
                            )
                        )
                        return fut
                else:
                    fut.set_result(
                        SpeechPlaybackResult(
                            job_id=job_id,
                            status=SpeechLifecycleState.FAILED,
                            error_code="TTS_RESOURCE_BLOCKED",
                            warnings=("Speech queue full; response retained as text.",),
                        )
                    )
                    return fut

            chunks = tuple(
                SpeechChunk(
                    chunk_id=f"{job_id}_c{idx:02d}",
                    job_id=job_id,
                    sequence_index=idx,
                    source_start=cs,
                    source_end=ce,
                    normalized_text=ctxt,
                    language=language,
                    voice_id=voice_id,
                    preset_id=voice_preset_id,
                    provider_id=provider_preference,
                    pause_after_ms=(100 if idx < len(raw_chunks) - 1 else 0),
                )
                for idx, (cs, ce, ctxt) in enumerate(raw_chunks)
            )
            job = SpeechJob(
                job_id=job_id,
                request_id=request_id or job_id,
                response_id=response_id or job_id,
                session_id=session_id,
                request_generation=self._active_generation,
                response_kind=response_kind,
                language=language,
                personality_id=personality_id,
                voice_preset_id=voice_preset_id,
                provider_preference=provider_preference,
                speed=speed,
                priority=priority,
                expires_at=expires_at,
                configuration_fingerprint=self._config_fingerprint_fn(),
                privacy_classification=privacy_classification,
                cancellation_reference=cancel_token,
                chunks=chunks,
                allow_cache=allow_cache,
                play_audio=play_audio,
            )
            st = _ActiveJobState(
                job=job,
                future=fut,
                cancel_event=threading.Event(),
                total_chunks=len(chunks),
                started_monotonic=time.monotonic(),
                warnings=list(chunk_warnings),
            )
            self._jobs[job_id] = st
            self._seq_counter += 1
            heapq.heappush(self._pending_heap, (int(priority), self._seq_counter, job_id))
            self._ensure_workers()
            self._cond.notify_all()
        return fut

    def _finish_job_if_needed(self, st: _ActiveJobState, status: SpeechLifecycleState, *, err: str | None = None, cancel_status: str = "NONE") -> None:
        with self._lock:
            if not st.future.done():
                elapsed = (time.monotonic() - st.started_monotonic) * 1000.0
                st.future.set_result(
                    SpeechPlaybackResult(
                        job_id=st.job.job_id,
                        status=status,
                        actual_provider=st.actual_provider,
                        total_chunks=st.total_chunks,
                        synthesized_chunks=st.synthesized_chunks,
                        cache_hits=st.cache_hits,
                        completed_chunks=st.completed_chunks,
                        partially_played_chunk=st.partially_played_chunk,
                        first_audio_ms=st.first_audio_ms,
                        elapsed_ms=elapsed,
                        cancellation_status=cancel_status,
                        cleanup_status="COMPLETE",
                        warnings=tuple(dict.fromkeys(st.warnings)),
                        error_code=err,
                    )
                )
            self._jobs.pop(st.job.job_id, None)

    def _synthesis_loop(self) -> None:
        q_cfg = self._config.voice.tts.queue
        c_cfg = self._config.voice.tts.cache
        while True:
            with self._lock:
                while not self._pending_heap and not self._shutdown_flag:
                    self._synth_state = SpeechLifecycleState.IDLE
                    self._cond.wait(timeout=0.5)
                if self._shutdown_flag:
                    self._synth_state = SpeechLifecycleState.SHUTTING_DOWN
                    return
                _, _, job_id = heapq.heappop(self._pending_heap)
                st = self._jobs.get(job_id)
                if st is None:
                    continue
                self._current_synth_job_id = job_id
                self._synth_state = SpeechLifecycleState.SYNTHESIZING

            job = st.job
            for ch in job.chunks:
                ok, reason = self._is_job_valid(st)
                if not ok:
                    st.warnings.append(reason)
                    self._finish_job_if_needed(st, SpeechLifecycleState.CANCELLED, err="TTS_CANCELLED", cancel_status="SYNTHESIS_CANCELLED")
                    break

                # Backpressure when ready-audio buffer reaches max_ready_chunks or max_ready_audio_bytes
                with self._ready_cond:
                    while (
                        (len(self._ready_chunks) >= q_cfg.maximum_ready_chunks or self._ready_bytes >= q_cfg.maximum_ready_audio_bytes)
                        and not self._shutdown_flag
                        and not st.cancel_event.is_set()
                        and job.request_generation == self._active_generation
                    ):
                        self._ready_cond.wait(timeout=0.1)

                ok, reason = self._is_job_valid(st)
                if not ok:
                    st.warnings.append(reason)
                    self._finish_job_if_needed(st, SpeechLifecycleState.CANCELLED, err="TTS_CANCELLED", cancel_status="SYNTHESIS_CANCELLED")
                    break

                # Static phrase cache lookup (only if eligible)
                wf: SpeechWaveform | None = None
                from_cache = False
                prov_used = job.provider_preference
                err_code: str | None = None
                err_msg = ""

                dec = evaluate_cache_eligibility(
                    ch.normalized_text,
                    response_kind=job.response_kind,
                    provider_id=("kokoro_onnx" if job.provider_preference in {"auto", "kokoro_onnx"} else job.provider_preference),
                    privacy_classification=job.privacy_classification,
                    config=c_cfg,
                ) if False else evaluate_cache_eligibility(
                    ch.normalized_text,
                    response_kind=job.response_kind,
                    provider_id=("kokoro_onnx" if job.provider_preference in {"auto", "kokoro_onnx"} else job.provider_preference),
                    privacy_status=job.privacy_classification,
                    config=c_cfg,
                )
                ckey = ""
                if job.allow_cache and dec.eligible:
                    ckey = compute_speech_cache_key(
                        provider_id="kokoro_onnx",
                        model_asset_digest=self._model_digest_fn(),
                        voice_id=ch.voice_id or job.voice_preset_id,
                        language=ch.language,
                        normalized_text=ch.normalized_text,
                        speech_speed=job.speed,
                    )
                    wf = self._cache.get(ckey)
                    if wf is not None:
                        from_cache = True
                        prov_used = "kokoro_onnx_cache"
                        st.cache_hits += 1

                if wf is None:
                    req = SpeechRequest(
                        request_id=ch.chunk_id,
                        text=ch.normalized_text,
                        requested_language=ch.language,
                        voice_id=ch.voice_id,
                        preset_id=ch.preset_id,
                        speed=job.speed,
                        cancellation_reference=job.cancellation_reference,
                        playback_requested=False,
                    )
                    res = self._synthesizer_fn(req)
                    prov_used = getattr(res, "provider_id", prov_used)
                    err_code = getattr(res, "error_code", None)
                    err_msg = getattr(res, "message", "")
                    wf = getattr(res, "waveform", None)
                    st.synthesized_chunks += 1

                    # Re-check stale/cancelled immediately after native synthesis
                    ok_after, reason_after = self._is_job_valid(st)
                    if not ok_after:
                        st.warnings.append(reason_after)
                        self._finish_job_if_needed(st, SpeechLifecycleState.CANCELLED, err="TTS_CANCELLED", cancel_status="SYNTHESIS_CANCELLED")
                        break

                    if wf is not None and job.allow_cache and dec.eligible and ckey and prov_used == "kokoro_onnx":
                        self._cache.put(ckey, wf, static_phrase_key=dec.static_phrase_key)

                if ckey and wf is not None:
                    self._cache.pin(ckey)

                byte_sz = len(wf.pcm16_bytes) if wf is not None else 0
                prep = _PreparedChunk(
                    job=job,
                    chunk=SpeechChunk(**{**{k: getattr(ch, k) for k in ch.__dataclass_fields__}, "cache_key": ckey}),
                    waveform=wf,
                    byte_size=byte_sz,
                    provider_id=prov_used,
                    from_cache=from_cache,
                    error_code=err_code,
                    error_message=err_msg,
                )
                with self._ready_cond:
                    self._ready_chunks.append(prep)
                    self._ready_bytes += byte_sz
                    self._ready_cond.notify_all()

            with self._lock:
                self._current_synth_job_id = None

    def _playback_loop(self) -> None:
        while True:
            with self._ready_cond:
                while not self._ready_chunks and not self._shutdown_flag:
                    self._play_state = SpeechLifecycleState.IDLE
                    self._ready_cond.wait(timeout=0.5)
                if self._shutdown_flag and not self._ready_chunks:
                    self._play_state = SpeechLifecycleState.SHUTTING_DOWN
                    return
                prep = self._ready_chunks.pop(0)
                self._ready_bytes = max(0, self._ready_bytes - prep.byte_size)
                self._ready_cond.notify_all()

            st = self._jobs.get(prep.job.job_id)
            if st is None:
                if prep.chunk.cache_key:
                    self._cache.unpin(prep.chunk.cache_key)
                continue

            ok, reason = self._is_job_valid(st)
            if not ok:
                if prep.chunk.cache_key:
                    self._cache.unpin(prep.chunk.cache_key)
                st.warnings.append(reason)
                self._finish_job_if_needed(st, SpeechLifecycleState.CANCELLED, err="TTS_CANCELLED", cancel_status="PLAYBACK_STOPPED")
                continue

            if not st.actual_provider:
                st.actual_provider = prep.provider_id

            if prep.waveform is None:
                if prep.chunk.cache_key:
                    self._cache.unpin(prep.chunk.cache_key)
                self._finish_job_if_needed(
                    st,
                    SpeechLifecycleState.FAILED,
                    err=prep.error_code or "TTS_SYNTHESIS_FAILED",
                )
                continue

            if not prep.job.play_audio:
                if st.first_audio_ms is None:
                    st.first_audio_ms = (time.monotonic() - st.started_monotonic) * 1000.0
                st.completed_chunks += 1
                if prep.chunk.cache_key:
                    self._cache.unpin(prep.chunk.cache_key)
                if st.completed_chunks >= st.total_chunks:
                    self._finish_job_if_needed(st, SpeechLifecycleState.COMPLETED)
                continue

            # Half-duplex microphone & wakeword suspension across all chunks of this job
            try:
                self._mic.prepare_for_playback()
                with self._lock:
                    self._play_state = SpeechLifecycleState.PLAYING
                    self._current_play_job_id = prep.job.job_id
                if st.first_audio_ms is None:
                    st.first_audio_ms = (time.monotonic() - st.started_monotonic) * 1000.0
                play_st, _play_ms = self._speaker.play_waveform(
                    prep.waveform,
                    cancel_token=prep.job.cancellation_reference,
                )
            except Exception as exc:  # noqa: BLE001
                st.warnings.append(str(exc))
                if prep.chunk.cache_key:
                    self._cache.unpin(prep.chunk.cache_key)
                self._mic.finish_playback(apply_cooldown=False)
                self._finish_job_if_needed(st, SpeechLifecycleState.FAILED, err="TTS_PLAYBACK_FAILED")
                continue
            finally:
                if prep.chunk.cache_key:
                    self._cache.unpin(prep.chunk.cache_key)
                with self._lock:
                    self._current_play_job_id = None

            if play_st == "cancelled" or st.cancel_event.is_set() or prep.job.request_generation != self._active_generation:
                st.partially_played_chunk = prep.chunk.sequence_index
                self._mic.finish_playback(apply_cooldown=True)
                self._finish_job_if_needed(st, SpeechLifecycleState.CANCELLED, err="TTS_CANCELLED", cancel_status="PLAYBACK_STOPPED")
                continue

            st.completed_chunks += 1
            if st.completed_chunks >= st.total_chunks:
                self._mic.finish_playback(apply_cooldown=True)
                self._finish_job_if_needed(st, SpeechLifecycleState.COMPLETED)

    def stop_speaking(self, *, reason: str = "user_stop") -> dict[str, Any]:
        """Immediately halt playback, cancel queued/active speech, & report cleanup honestly."""
        with self._lock:
            self._active_generation += 1
            self._play_state = SpeechLifecycleState.STOPPING
            cancelled_jobs = len(self._jobs)
            for st in list(self._jobs.values()):
                st.cancel_event.set()
                if st.job.job_id != self._current_play_job_id and st.job.job_id != self._current_synth_job_id:
                    self._finish_job_if_needed(
                        st,
                        SpeechLifecycleState.CANCELLED,
                        err="TTS_CANCELLED",
                        cancel_status=InterruptionOutcome.SYNTHESIS_CANCELLED.value,
                    )
            self._pending_heap.clear()
            for prep in self._ready_chunks:
                if prep.chunk.cache_key:
                    self._cache.unpin(prep.chunk.cache_key)
            self._ready_chunks.clear()
            self._ready_bytes = 0
            self._ready_cond.notify_all()
            self._cond.notify_all()

        pb_stopped = False
        try:
            self._speaker.stop_playback()
            pb_stopped = True
        except Exception:  # noqa: BLE001
            pb_stopped = False

        nat_cancelled = False
        if self._cancel_provider_fn is not None:
            try:
                nat_cancelled = bool(self._cancel_provider_fn())
            except Exception:  # noqa: BLE001
                nat_cancelled = False

        outcome = (
            InterruptionOutcome.PLAYBACK_STOPPED.value
            if pb_stopped
            else InterruptionOutcome.CLEANUP_UNVERIFIED.value
        )
        return {
            "reason": reason,
            "generation": self._active_generation,
            "cancelled_jobs": cancelled_jobs,
            "playback_stopped": pb_stopped,
            "native_cleanup_requested": nat_cancelled,
            "outcome": outcome,
        }

    def clear_pending(self) -> int:
        with self._lock:
            cleared = 0
            while self._pending_heap:
                _, _, jid = heapq.heappop(self._pending_heap)
                st = self._jobs.get(jid)
                if st is not None:
                    st.cancel_event.set()
                    self._finish_job_if_needed(st, SpeechLifecycleState.CANCELLED, err="TTS_CANCELLED", cancel_status="SYNTHESIS_CANCELLED")
                    cleared += 1
            return cleared

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            q_cfg = self._config.voice.tts.queue
            return {
                "enabled": q_cfg.enabled,
                "asynchronous": q_cfg.asynchronous,
                "active_generation": self._active_generation,
                "synthesis_state": self._synth_state.value,
                "playback_state": self._play_state.value,
                "pending_jobs": len(self._pending_heap),
                "active_jobs": len(self._jobs),
                "ready_chunks": len(self._ready_chunks),
                "ready_audio_bytes": self._ready_bytes,
                "mic_suspended": self._mic.is_suspended_for_playback,
                "limits": {
                    "maximum_pending_jobs": q_cfg.maximum_pending_jobs,
                    "maximum_chunks_per_job": q_cfg.maximum_chunks_per_job,
                    "preferred_chunk_characters": q_cfg.preferred_chunk_characters,
                    "maximum_chunk_characters": q_cfg.maximum_chunk_characters,
                    "prefetch_chunks": q_cfg.prefetch_chunks,
                    "maximum_ready_chunks": q_cfg.maximum_ready_chunks,
                    "maximum_ready_audio_bytes": q_cfg.maximum_ready_audio_bytes,
                    "maximum_concurrent_synthesis": q_cfg.maximum_concurrent_synthesis,
                    "maximum_concurrent_playback": q_cfg.maximum_concurrent_playback,
                },
            }

    def shutdown(self) -> dict[str, Any]:
        with self._lock:
            self._shutdown_flag = True
        rep = self.stop_speaking(reason="application_shutdown")
        self._mic.mark_user_disabled_listening(True)
        for th in (self._play_thread, self._synth_thread):
            if th is not None and th.is_alive():
                th.join(timeout=1.0)
        return rep
