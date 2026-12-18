"""Centralized keyboard key catalog and allowlisted shortcut registry."""

from __future__ import annotations

from dataclasses import dataclass

from jarvis_lite.tools.input_control.errors import InputValidationError

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt


@dataclass(frozen=True)
class KeySpec:
    canonical: str
    vk: int
    extended: bool = False


KEY_CATALOG: dict[str, KeySpec] = {
    **{chr(c).lower(): KeySpec(chr(c).upper(), c) for c in range(ord("A"), ord("Z") + 1)},
    **{str(d): KeySpec(str(d), 0x30 + d) for d in range(10)},
    **{f"f{i}": KeySpec(f"F{i}", 0x6F + i) for i in range(1, 13)},
    "enter": KeySpec("Enter", 0x0D),
    "return": KeySpec("Enter", 0x0D),
    "escape": KeySpec("Escape", 0x1B),
    "esc": KeySpec("Escape", 0x1B),
    "tab": KeySpec("Tab", 0x09),
    "space": KeySpec("Space", 0x20),
    "backspace": KeySpec("Backspace", 0x08),
    "delete": KeySpec("Delete", 0x2E, extended=True),
    "del": KeySpec("Delete", 0x2E, extended=True),
    "up": KeySpec("ArrowUp", 0x26, extended=True),
    "arrowup": KeySpec("ArrowUp", 0x26, extended=True),
    "down": KeySpec("ArrowDown", 0x28, extended=True),
    "arrowdown": KeySpec("ArrowDown", 0x28, extended=True),
    "left": KeySpec("ArrowLeft", 0x25, extended=True),
    "arrowleft": KeySpec("ArrowLeft", 0x25, extended=True),
    "right": KeySpec("ArrowRight", 0x27, extended=True),
    "arrowright": KeySpec("ArrowRight", 0x27, extended=True),
    "home": KeySpec("Home", 0x24, extended=True),
    "end": KeySpec("End", 0x23, extended=True),
    "pageup": KeySpec("PageUp", 0x21, extended=True),
    "pgup": KeySpec("PageUp", 0x21, extended=True),
    "pagedown": KeySpec("PageDown", 0x22, extended=True),
    "pgdn": KeySpec("PageDown", 0x22, extended=True),
}

APPROVED_SHORTCUTS: dict[str, tuple[tuple[int, ...], KeySpec]] = {
    "ctrl+a": ((VK_CONTROL,), KEY_CATALOG["a"]),
    "ctrl+c": ((VK_CONTROL,), KEY_CATALOG["c"]),
    "ctrl+v": ((VK_CONTROL,), KEY_CATALOG["v"]),
    "ctrl+z": ((VK_CONTROL,), KEY_CATALOG["z"]),
    "ctrl+y": ((VK_CONTROL,), KEY_CATALOG["y"]),
    "ctrl+f": ((VK_CONTROL,), KEY_CATALOG["f"]),
    "ctrl+home": ((VK_CONTROL,), KEY_CATALOG["home"]),
    "ctrl+end": ((VK_CONTROL,), KEY_CATALOG["end"]),
    "shift+tab": ((VK_SHIFT,), KEY_CATALOG["tab"]),
}

PROHIBITED_SHORTCUTS = frozenset(
    {
        "ctrl+alt+delete",
        "ctrl+alt+del",
        "win+r",
        "win+x",
        "alt+f4",
        "ctrl+shift+esc",
        "ctrl+alt+f12",
    }
)


def resolve_single_key(key_name: str) -> KeySpec:
    if not isinstance(key_name, str) or not key_name.strip():
        raise InputValidationError("Key name cannot be empty.", "INVALID_KEY")
    cleaned = key_name.strip().lower().replace(" ", "")
    spec = KEY_CATALOG.get(cleaned)
    if spec is None:
        raise InputValidationError(f"Unsupported or unknown key '{key_name}'.", "UNKNOWN_KEY")
    return spec


def resolve_approved_shortcut(shortcut_spec: str) -> tuple[str, tuple[int, ...], KeySpec]:
    if not isinstance(shortcut_spec, str) or not shortcut_spec.strip():
        raise InputValidationError("Shortcut cannot be empty.", "INVALID_SHORTCUT")
    norm = "+".join(
        p.strip().lower()
        for p in shortcut_spec.strip().replace(" ", "+").split("+")
        if p.strip()
    )
    if norm in PROHIBITED_SHORTCUTS:
        raise InputValidationError(
            f"Shortcut '{norm}' is prohibited by security policy.",
            "PROHIBITED_SHORTCUT",
        )
    entry = APPROVED_SHORTCUTS.get(norm)
    if entry is None:
        raise InputValidationError(
            f"Shortcut '{shortcut_spec}' is not in the approved shortcut registry.",
            "UNAPPROVED_SHORTCUT",
        )
    return norm, entry[0], entry[1]
