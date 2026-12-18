"""Bounded, session-local TextEditReceipt history (no raw document text stored)."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from jarvis_lite.tools.file_control.editing.models import (
    TextContentVersion,
    TextEditReceipt,
    TextOperation,
)


class TextEditReceiptStore:
    """In-memory session-bound audit store for text edit operations."""

    def __init__(self, *, session_id: str = "default", max_receipts: int = 20) -> None:
        self._session_id = session_id
        self._max_receipts = max(1, int(max_receipts))
        self._lock = threading.Lock()
        self._receipts: list[TextEditReceipt] = []

    def set_session_id(self, session_id: str) -> None:
        with self._lock:
            if session_id and session_id != self._session_id:
                self._receipts.clear()
                self._session_id = session_id

    def record(
        self,
        *,
        request_id: str,
        operation: TextOperation,
        root_id: str,
        relative_path: str,
        source_version_id: str | None,
        destination_version: TextContentVersion | None,
        backup_reference: dict[str, Any] | None,
        mutation_submitted: bool,
        verification_status: str,
        side_effect_possible: bool,
        warnings: tuple[str, ...] = (),
    ) -> TextEditReceipt:
        rec = TextEditReceipt(
            receipt_id=uuid.uuid4().hex[:12],
            request_id=request_id,
            operation=operation,
            root_id=root_id,
            relative_path=relative_path,
            source_version_id=source_version_id,
            destination_version=destination_version,
            backup_reference=backup_reference,
            mutation_submitted=mutation_submitted,
            verification_status=verification_status,
            side_effect_possible=side_effect_possible,
            completed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            warnings=warnings,
        )
        with self._lock:
            self._receipts.append(rec)
            if len(self._receipts) > self._max_receipts:
                self._receipts = self._receipts[-self._max_receipts :]
        return rec

    def last_receipt(self) -> TextEditReceipt | None:
        with self._lock:
            return self._receipts[-1] if self._receipts else None

    def list_receipts(self) -> list[TextEditReceipt]:
        with self._lock:
            return list(self._receipts)

    def clear(self) -> int:
        with self._lock:
            n = len(self._receipts)
            self._receipts.clear()
            return n
