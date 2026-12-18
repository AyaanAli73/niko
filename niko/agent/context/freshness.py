"""Context freshness and live target identity validation (Phase 09 Part 9.3)."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from niko.agent.context.models import (
    ContextRecord,
    ContextResolutionStatus,
    ContextStatus,
    VerifiedResultSet,
)


@dataclass(frozen=True)
class FreshnessCheckResult:
    valid: bool
    status: ContextResolutionStatus
    reason: str = ""


class ContextFreshnessValidator:
    """Verifies TTL, status, browser session/page identity, and foreground window identity."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        browser_page_probe: Callable[[str, str], tuple[bool, str]] | None = None,
        window_probe: Callable[[str, str], tuple[bool, str]] | None = None,
    ) -> None:
        self._clock = clock
        self._browser_probe = browser_page_probe
        self._window_probe = window_probe

    def validate_result_set(self, result_set: VerifiedResultSet) -> FreshnessCheckResult:
        now = self._clock()
        if result_set.status != ContextStatus.ACTIVE:
            return FreshnessCheckResult(False, ContextResolutionStatus.CONTEXT_INVALID, "Result set is no longer active.")
        if now > result_set.expires_at_monotonic or now > result_set.max_lifetime_monotonic:
            return FreshnessCheckResult(False, ContextResolutionStatus.CONTEXT_EXPIRED, "Search results have expired.")
        if self._browser_probe is not None and result_set.originating_page_id:
            ok, reason = self._browser_probe(result_set.browser_session_id, result_set.originating_page_id)
            if not ok:
                code = (
                    ContextResolutionStatus.PAGE_CHANGED
                    if "page" in reason.lower() or "closed" in reason.lower()
                    else ContextResolutionStatus.CONTEXT_INVALID
                )
                return FreshnessCheckResult(False, code, reason)
        return FreshnessCheckResult(True, ContextResolutionStatus.RESOLVED, "Result set fresh.")

    def validate_application_record(self, record: ContextRecord) -> FreshnessCheckResult:
        now = self._clock()
        if record.status != ContextStatus.ACTIVE:
            return FreshnessCheckResult(False, ContextResolutionStatus.CONTEXT_INVALID, "Application context inactive.")
        if now > record.expires_at_monotonic or now > record.max_lifetime_monotonic:
            return FreshnessCheckResult(False, ContextResolutionStatus.CONTEXT_EXPIRED, "Application context expired.")
        if self._window_probe is not None and record.app_identity:
            ok, reason = self._window_probe(record.app_identity, record.window_id)
            if not ok:
                code = (
                    ContextResolutionStatus.APPLICATION_CHANGED
                    if "foreground" in reason.lower() or "active" in reason.lower() or "changed" in reason.lower()
                    else ContextResolutionStatus.TARGET_NOT_FOUND
                )
                return FreshnessCheckResult(False, code, reason)
        return FreshnessCheckResult(True, ContextResolutionStatus.RESOLVED, "Application context fresh.")
