"""Phase 08 Part 8.4 authorized UIA, Playwright, and physical screen interaction."""

from niko.vision.interaction.authorization import ExactTargetAuthorizationStore
from niko.vision.interaction.backends import (
    click_browser_element_live,
    invoke_uia_control,
    verify_point_belongs_to_hwnd,
)
from niko.vision.interaction.execution_bridge import ScreenInteractionService
from niko.vision.interaction.models import (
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
