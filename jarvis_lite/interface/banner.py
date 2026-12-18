"""Dynamic startup banner reflecting live runtime and foundation status."""

from __future__ import annotations

import platform

from jarvis_lite.config.schema import EffectiveConfigSnapshot
from jarvis_lite.project_info import VERSION


def render_banner(
    snapshot: EffectiveConfigSnapshot,
    *,
    foundation_ready: bool,
    use_color: bool = False,
) -> str:
    """Render the JARVIS Lite startup banner using live runtime state."""
    py_ver = ".".join(platform.python_version_tuple()[:2])
    status_label = "Foundation Ready" if foundation_ready else "Initialization Issues"
    header = "J A R V I S  L I T E"
    if use_color:
        header = f"\033[96m{header}\033[0m"

    lines = [
        "==============================================",
        f"               {header}",
        "              Personal Desktop Assistant",
        "==============================================",
        "",
        f"Version       : {VERSION}",
        f"Runtime       : Python {py_ver}",
        "AI Mode       : Rule-based",
        "Connectivity  : Offline-ready",
        f"Profile       : {snapshot.effective_profile}",
        f"Status        : {status_label}",
        "",
        'Type "help" to see available commands.',
        'Type "exit" to close the assistant.',
        "",
    ]
    return "\n".join(lines)
