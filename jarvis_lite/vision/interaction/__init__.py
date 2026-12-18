"""Phase 08 Part 8.4 authorized UIA, Playwright, and physical screen interaction."""

from jarvis_lite.vision.interaction.authorization import ExactTargetAuthorizationStore
from jarvis_lite.vision.interaction.backends import (
    click_browser_element_live,
    invoke_uia_control,
    verify_point_belongs_to_hwnd,
)
from jarvis_lite.vision.interaction.execution_bridge import ScreenInteractionService
from jarvis_lite.vision.interaction.models import (
    ExactTargetAuthorization,
    ScreenActionReceipt,
)

__all__ = [
    "ExactTargetAuthorization",
    "ExactTargetAuthorizationStore",
    "ScreenActionReceipt",
    "ScreenInteractionService",
    "click_browser_element_live",
    "invoke_uia_control",
    "verify_point_belongs_to_hwnd",
]
