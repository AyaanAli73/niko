"""GUI Unicode typing, editable-control guards, and clipboard preservation (Phase 04 Part 4.3)."""

from jarvis_lite.tools.text_control.clipboard_adapter import (
    Win32ClipboardAdapter,
    win32_clipboard_adapter,
)
from jarvis_lite.tools.text_control.clipboard_transaction import (
    execute_clipboard_paste_transaction,
)
from jarvis_lite.tools.text_control.models import (
    ClipboardSnapshot,
    GuiTargetClassification,
    GuiTargetInspection,
    GuiTextOutcome,
    GuiTypingResult,
)
from jarvis_lite.tools.text_control.target_guard import (
    FocusedControlDetails,
    GuiTextTargetGuard,
)
from jarvis_lite.tools.text_control.typing_service import GuiTypingService

__all__ = [
    "ClipboardSnapshot",
    "FocusedControlDetails",
    "GuiTargetClassification",
    "GuiTargetInspection",
    "GuiTextOutcome",
    "GuiTextTargetGuard",
    "GuiTypingResult",
    "GuiTypingService",
    "Win32ClipboardAdapter",
    "execute_clipboard_paste_transaction",
    "win32_clipboard_adapter",
]
