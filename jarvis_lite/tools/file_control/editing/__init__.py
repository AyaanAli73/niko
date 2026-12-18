"""Bounded plain-text reading, backup protection, and atomic writing (Phase 04 Part 4.3)."""

from jarvis_lite.tools.file_control.editing.atomic_writer import (
    AtomicCommitOutcome,
    AtomicTextWriter,
)
from jarvis_lite.tools.file_control.editing.backup_manager import TextBackupManager
from jarvis_lite.tools.file_control.editing.edit_receipts import TextEditReceiptStore
from jarvis_lite.tools.file_control.editing.editing_service import (
    TextEditExecutionResult,
    TextEditingService,
)
from jarvis_lite.tools.file_control.editing.errors import (
    TEXT_CONTROL_ERROR_CODES,
    TextControlError,
)
from jarvis_lite.tools.file_control.editing.models import (
    BackupRecord,
    NewlineStyle,
    OccurrencePolicy,
    TextContentVersion,
    TextEditOutcome,
    TextEditPlan,
    TextEditPreview,
    TextEditReceipt,
    TextOperation,
    TextReadResult,
)

__all__ = [
    "AtomicCommitOutcome",
    "AtomicTextWriter",
    "BackupRecord",
    "NewlineStyle",
    "OccurrencePolicy",
    "TEXT_CONTROL_ERROR_CODES",
    "TextBackupManager",
    "TextContentVersion",
    "TextControlError",
    "TextEditExecutionResult",
    "TextEditOutcome",
    "TextEditPlan",
    "TextEditPreview",
    "TextEditReceipt",
    "TextEditReceiptStore",
    "TextEditingService",
    "TextOperation",
    "TextReadResult",
]
