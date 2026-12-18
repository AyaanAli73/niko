"""Bounded, thread-safe in-memory short-term context store (Phase 09 Part 9.3)."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from dataclasses import replace

from niko.agent.context.models import (
    ClarificationState,
    ContextRecord,
    ContextStatus,
    ContextType,
    SelectionContext,
    VerifiedResultSet,
)


class ShortTermContextStore:
    """Ephemeral, bounded, generation-guarded short-term conversational context store."""

    def __init__(
        self,
        *,
        ttl_seconds: float = 120.0,
        max_lifetime_seconds: float = 300.0,
        max_context_records: int = 20,
        max_result_sets: int = 5,
        max_results_per_set: int = 20,
        max_context_bytes: int = 32768,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._lock = threading.RLock()
        self._ttl_seconds = max(5.0, float(ttl_seconds))
        self._max_lifetime_seconds = max(self._ttl_seconds, float(max_lifetime_seconds))
        self._max_records = max(1, int(max_context_records))
        self._max_result_sets = max(1, int(max_result_sets))
        self._max_results_per_set = max(1, int(max_results_per_set))
        self._max_bytes = max(1024, int(max_context_bytes))
        self._clock = clock

        self._generation = 0
        self._records: dict[str, ContextRecord] = {}
        self._result_sets: dict[str, VerifiedResultSet] = {}
        self._latest_selection: SelectionContext | None = None
        self._active_clarification: ClarificationState | None = None
        self._job_generations: dict[str, int] = {}

    @property
    def generation(self) -> int:
        with self._lock:
            return self._generation

    def publish_record(self, record: ContextRecord, *, job_generation: int = 1) -> ContextRecord:
        with self._lock:
            now = self._clock()
            self._prune_expired_locked(now)
            prev_job_gen = self._job_generations.get(record.source_job_id, 0)
            if job_generation < prev_job_gen:
                return replace(record, status=ContextStatus.INVALIDATED)
            self._job_generations[record.source_job_id] = job_generation

            self._generation += 1
            capped_exp = min(
                record.expires_at_monotonic,
                record.created_at_monotonic + self._max_lifetime_seconds,
            )
            stored = replace(
                record,
                context_generation=self._generation,
                expires_at_monotonic=capped_exp,
            )
            self._records[stored.context_id] = stored
            self._enforce_record_limits_locked()
            return stored

    def publish_result_set(self, result_set: VerifiedResultSet, *, job_generation: int = 1) -> VerifiedResultSet:
        with self._lock:
            now = self._clock()
            self._prune_expired_locked(now)
            prev_job_gen = self._job_generations.get(result_set.source_job_id, 0)
            if job_generation < prev_job_gen:
                return replace(result_set, status=ContextStatus.INVALIDATED)
            self._job_generations[result_set.source_job_id] = job_generation

            self._generation += 1
            bounded_results = result_set.results[: self._max_results_per_set]
            stored = replace(
                result_set,
                observation_generation=self._generation,
                results=bounded_results,
            )
            self._result_sets[stored.result_set_id] = stored
            while len(self._result_sets) > self._max_result_sets:
                oldest_id = min(
                    self._result_sets,
                    key=lambda k: (
                        0 if self._result_sets[k].status != ContextStatus.ACTIVE else 1,
                        self._result_sets[k].created_at_monotonic,
                    ),
                )
                del self._result_sets[oldest_id]
            self._enforce_bytes_budget_locked()
            return stored

    def publish_selection(self, selection: SelectionContext) -> SelectionContext:
        with self._lock:
            self._latest_selection = selection
            rs = self._result_sets.get(selection.result_set_id)
            if rs is not None:
                self._result_sets[rs.result_set_id] = replace(
                    rs,
                    selected_result_id=selection.selected_result_id,
                )
            return selection

    def set_clarification(self, state: ClarificationState | None) -> None:
        with self._lock:
            self._active_clarification = state

    def get_active_clarification(self) -> ClarificationState | None:
        with self._lock:
            now = self._clock()
            if self._active_clarification is not None and now > self._active_clarification.expires_at_monotonic:
                self._active_clarification = None
            return self._active_clarification

    def get_active_records(self, *, context_type: ContextType | None = None) -> tuple[ContextRecord, ...]:
        with self._lock:
            now = self._clock()
            self._prune_expired_locked(now)
            items = [
                r
                for r in self._records.values()
                if r.status == ContextStatus.ACTIVE
                and now <= r.expires_at_monotonic
                and now <= r.max_lifetime_monotonic
                and (context_type is None or r.context_type == context_type)
            ]
            items.sort(key=lambda r: r.context_generation, reverse=True)
            return tuple(items)

    def get_active_result_sets(self) -> tuple[VerifiedResultSet, ...]:
        with self._lock:
            now = self._clock()
            self._prune_expired_locked(now)
            items = [
                rs
                for rs in self._result_sets.values()
                if rs.status == ContextStatus.ACTIVE
                and now <= rs.expires_at_monotonic
                and now <= rs.max_lifetime_monotonic
            ]
            items.sort(key=lambda rs: rs.observation_generation, reverse=True)
            return tuple(items)

    def get_latest_selection(self) -> SelectionContext | None:
        with self._lock:
            now = self._clock()
            self._prune_expired_locked(now)
            if self._latest_selection is None:
                return None
            rs = self._result_sets.get(self._latest_selection.result_set_id)
            if rs is None or rs.status != ContextStatus.ACTIVE or now > rs.expires_at_monotonic:
                return None
            return self._latest_selection

    def invalidate_by_page(self, page_id: str) -> int:
        with self._lock:
            count = 0
            for cid, rec in list(self._records.items()):
                if rec.browser_page_id == page_id and rec.status == ContextStatus.ACTIVE:
                    self._records[cid] = replace(rec, status=ContextStatus.INVALIDATED)
                    count += 1
            for rsid, rs in list(self._result_sets.items()):
                if rs.originating_page_id == page_id and rs.status == ContextStatus.ACTIVE:
                    self._result_sets[rsid] = replace(rs, status=ContextStatus.INVALIDATED)
                    count += 1
            if self._latest_selection and self._latest_selection.lineage_page_id == page_id:
                self._latest_selection = None
            return count

    def invalidate_by_app(self, app_identity: str) -> int:
        with self._lock:
            count = 0
            low = app_identity.lower()
            for cid, rec in list(self._records.items()):
                if rec.app_identity.lower() == low and rec.status == ContextStatus.ACTIVE:
                    self._records[cid] = replace(rec, status=ContextStatus.INVALIDATED)
                    count += 1
            for rsid, rs in list(self._result_sets.items()):
                if rs.app_identity.lower() == low and rs.status == ContextStatus.ACTIVE:
                    self._result_sets[rsid] = replace(rs, status=ContextStatus.INVALIDATED)
                    count += 1
            return count

    def clear_all(self) -> int:
        with self._lock:
            cleared = len(self._records) + len(self._result_sets)
            self._records.clear()
            self._result_sets.clear()
            self._latest_selection = None
            self._active_clarification = None
            self._generation += 1
            return cleared

    def snapshot_stats(self) -> dict[str, int]:
        with self._lock:
            now = self._clock()
            self._prune_expired_locked(now)
            return {
                "generation": self._generation,
                "active_records": sum(1 for r in self._records.values() if r.status == ContextStatus.ACTIVE),
                "active_result_sets": sum(1 for rs in self._result_sets.values() if rs.status == ContextStatus.ACTIVE),
                "has_selection": int(self._latest_selection is not None),
                "has_clarification": int(self._active_clarification is not None),
            }

    def _prune_expired_locked(self, now: float) -> None:
        for cid, rec in list(self._records.items()):
            if rec.status == ContextStatus.ACTIVE and (now > rec.expires_at_monotonic or now > rec.max_lifetime_monotonic):
                del self._records[cid]
            elif rec.status != ContextStatus.ACTIVE:
                del self._records[cid]
        for rsid, rs in list(self._result_sets.items()):
            if rs.status == ContextStatus.ACTIVE and (now > rs.expires_at_monotonic or now > rs.max_lifetime_monotonic):
                del self._result_sets[rsid]
            elif rs.status != ContextStatus.ACTIVE:
                del self._result_sets[rsid]
        if self._active_clarification is not None and now > self._active_clarification.expires_at_monotonic:
            self._active_clarification = None

    def _enforce_record_limits_locked(self) -> None:
        while len(self._records) > self._max_records:
            oldest_id = min(self._records, key=lambda k: self._records[k].created_at_monotonic)
            del self._records[oldest_id]
        self._enforce_bytes_budget_locked()

    def _enforce_bytes_budget_locked(self) -> None:
        while self._estimated_bytes_locked() > self._max_bytes and (self._records or self._result_sets):
            if self._records:
                oldest_id = min(self._records, key=lambda k: self._records[k].created_at_monotonic)
                del self._records[oldest_id]
            elif self._result_sets:
                oldest_rs = min(self._result_sets, key=lambda k: self._result_sets[k].created_at_monotonic)
                del self._result_sets[oldest_rs]

    def _estimated_bytes_locked(self) -> int:
        payload = {
            "records": [r.query_text + r.window_title + r.app_identity for r in self._records.values()],
            "result_sets": [rs.to_safe_dict() for rs in self._result_sets.values()],
        }
        return len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
