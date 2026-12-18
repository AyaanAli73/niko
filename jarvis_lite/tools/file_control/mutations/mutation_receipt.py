"""Bounded, session-local MutationReceipt store preserving future undo evidence."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from jarvis_lite.tools.file_control.mutations.models import (
    FileObjectIdentity,
    MutationOperation,
    MutationReceipt,
)


class MutationReceiptStore:
    """In-memory bounded receipt history cleared on session change or shutdown."""

    def __init__(self, *, session_id: str = "default", max_receipts: int = 20) -> None:
        self._session_id = session_id
        self._max_receipts = max(1, int(max_receipts))
        self._lock = threading.Lock()
        self._receipts: list[MutationReceipt] = []

    def set_session_id(self, session_id: str) -> None:
        with self._lock:
            if session_id and session_id != self._session_id:
                self._receipts.clear()
                self._session_id = session_id

    def record(
        self,
        *,
        request_id: str,
        operation: MutationOperation,
        root_id: str,
        source_relative_path: str | None,
        destination_relative_path: str,
        source_identity_before: FileObjectIdentity | None,
        destination_identity_after: FileObjectIdentity | None,
        mutation_submitted: bool,
        verification_status: str,
        side_effect_possible: bool,
        warnings: tuple[str, ...] = (),
    ) -> MutationReceipt:
        undo_candidate = (
            mutation_submitted
            and verification_status == "VERIFIED"
            and operation in {MutationOperation.RENAME_FILE, MutationOperation.RENAME_FOLDER}
        )
        undo_meta: dict[str, Any] = {
            "root_id": root_id,
            "operation": operation.value,
            "destination_relative_path": destination_relative_path,
        }
        if operation in {MutationOperation.CREATE_FOLDER, MutationOperation.CREATE_FILE}:
            undo_meta["original_nonexistence_verified"] = mutation_submitted
            undo_meta["created_identity"] = (
                destination_identity_after.to_dict() if destination_identity_after else None
            )
            undo_meta["note"] = "Future delete/undo requires explicit Part 4.5+ delete authorization."
        else:
            undo_meta["original_source_relative_path"] = source_relative_path
            undo_meta["source_identity_before"] = (
                source_identity_before.to_dict() if source_identity_before else None
            )
            undo_meta["destination_identity_after"] = (
                destination_identity_after.to_dict() if destination_identity_after else None
            )
            undo_meta["note"] = "Future undo requires fresh authorization and identity recheck."

        receipt = MutationReceipt(
            mutation_id=uuid.uuid4().hex[:12],
            request_id=request_id,
            operation=operation,
            root_id=root_id,
            source_relative_path=source_relative_path,
            destination_relative_path=destination_relative_path,
            source_identity_before=source_identity_before,
            destination_identity_after=destination_identity_after,
            mutation_submitted=mutation_submitted,
            verification_status=verification_status,
            side_effect_possible=side_effect_possible,
            completed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            undo_candidate=undo_candidate,
            undo_metadata=undo_meta,
            warnings=warnings,
        )
        with self._lock:
            self._receipts.append(receipt)
            if len(self._receipts) > self._max_receipts:
                self._receipts = self._receipts[-self._max_receipts :]
        return receipt

    def last_receipt(self) -> MutationReceipt | None:
        with self._lock:
            return self._receipts[-1] if self._receipts else None

    def list_receipts(self) -> list[MutationReceipt]:
        with self._lock:
            return list(self._receipts)

    def clear(self) -> int:
        with self._lock:
            n = len(self._receipts)
            self._receipts.clear()
            return n
