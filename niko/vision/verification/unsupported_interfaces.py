"""Unsupported interface classification & safe manual takeover guidance (Part 8.5)."""

from __future__ import annotations

import re
from dataclasses import dataclass

_UNSUPPORTED_PROCESS_RE = re.compile(
    r"(?:game|dxgi|vulkan|unreal|unity|godot|retroarch|obs64|steam|epicgameslauncher)",
    re.IGNORECASE,
)
_PROTECTED_TITLE_RE = re.compile(
    r"(?:windows security|user account control|lock screen|bitlocker|credential|drm|protected content)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class InterfaceSupportAssessment:
    supported: bool
    category: str  # supported | game_or_3d | canvas_or_webgl | custom_rendered | protected_or_uac | drm_content
    reason: str
    manual_takeover_required: bool
    allow_coordinate_fallback: bool = False


def assess_interface_support(
    *,
    process_name: str = "",
    window_title: str = "",
    control_type: str = "",
    has_semantic_targets: bool = True,
    is_protected: bool = False,
) -> InterfaceSupportAssessment:
    """Classify games, canvas, DRM, secure desktops, and custom UI conservatively."""
    if is_protected or _PROTECTED_TITLE_RE.search(window_title or ""):
        return InterfaceSupportAssessment(
            supported=False,
            category="protected_or_uac",
            reason="Protected OS, UAC, DRM, or credential interface cannot be automated.",
            manual_takeover_required=True,
        )
    if _UNSUPPORTED_PROCESS_RE.search(process_name or ""):
        return InterfaceSupportAssessment(
            supported=False,
            category="game_or_3d",
            reason=f"Process '{process_name}' uses a 3D/game interface without reliable semantic targets.",
            manual_takeover_required=True,
        )
    if control_type.upper() in {"CANVAS", "WEBGL"}:
        return InterfaceSupportAssessment(
            supported=False,
            category="canvas_or_webgl",
            reason="Canvas/WebGL interface lacks reliable semantic controls; manual interaction required.",
            manual_takeover_required=True,
        )
    if not has_semantic_targets:
        return InterfaceSupportAssessment(
            supported=False,
            category="custom_rendered",
            reason="No reliable eligible semantic control was exposed; blind coordinate clicking is disabled.",
            manual_takeover_required=True,
        )
    return InterfaceSupportAssessment(
        supported=True,
        category="supported",
        reason="Eligible semantic interface available.",
        manual_takeover_required=False,
    )
