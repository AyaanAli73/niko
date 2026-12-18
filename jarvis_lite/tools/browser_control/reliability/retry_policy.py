"""Bounded, cancellation-aware read-only retry executor."""

from __future__ import annotations

import time
from typing import Any, Callable, TypeVar

T = TypeVar("T")


def _is_cancelled(token: Any) -> bool:
    if token is None:
        return False
    if hasattr(token, "is_cancelled"):
        return bool(token.is_cancelled())
    if hasattr(token, "is_set"):
        return bool(token.is_set())
    return False


def execute_bounded_read_only(
    fn: Callable[[], T],
    *,
    is_read_only: bool,
    max_retries: int = 1,
    retry_delay_ms: int = 250,
    deadline_monotonic: float | None = None,
    cancellation_token: Any = None,
    should_retry_exc: Callable[[BaseException], bool] | None = None,
    clock_fn: Any = None,
    sleep_fn: Any = None,
) -> tuple[T, int]:
    """Execute read-only inspector with at most max_retries bounded retries; mutations get 0 retries."""
    clk = clock_fn or time.monotonic
    slp = sleep_fn or time.sleep
    allowed_retries = max(0, int(max_retries)) if is_read_only else 0
    attempts = 0
    while True:
        if _is_cancelled(cancellation_token):
            raise InterruptedError("Operation cancelled prior to read-only attempt.")
        try:
            res = fn()
            return res, attempts
        except BaseException as exc:
            if attempts >= allowed_retries:
                raise
            if should_retry_exc is not None and not should_retry_exc(exc):
                raise
            if _is_cancelled(cancellation_token):
                raise
            now = clk()
            if deadline_monotonic is not None and (deadline_monotonic - now) <= 0.15:
                raise
            attempts += 1
            delay_s = max(0.0, retry_delay_ms / 1000.0)
            if deadline_monotonic is not None:
                delay_s = min(delay_s, max(0.0, deadline_monotonic - now - 0.1))
            if delay_s > 0:
                slp(delay_s)
            if _is_cancelled(cancellation_token):
                raise InterruptedError("Operation cancelled during retry delay.")
