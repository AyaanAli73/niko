"""Trusted read-only starter template loader (data only, never imported or executed)."""

from __future__ import annotations

from pathlib import Path

from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.workflow_control.errors import WorkflowControlError

MAX_TEMPLATE_BYTES = 16_384

_TRUSTED_TEMPLATE_RELPATHS: dict[str, Path] = {
    "python/main": Path("assets") / "templates" / "python" / "main.py.txt",
    "web/index": Path("assets") / "templates" / "web" / "index.html.txt",
    "web/style": Path("assets") / "templates" / "web" / "style.css.txt",
    "web/script": Path("assets") / "templates" / "web" / "script.js.txt",
}


def is_known_template_id(template_id: str) -> bool:
    return isinstance(template_id, str) and template_id in _TRUSTED_TEMPLATE_RELPATHS


def list_trusted_template_ids() -> tuple[str, ...]:
    return tuple(sorted(_TRUSTED_TEMPLATE_RELPATHS))


def load_trusted_template(template_id: str, *, project_root: Path | None = None) -> str:
    """Load reviewed static UTF-8 template bytes by allowlisted ID only."""
    if not isinstance(template_id, str) or template_id not in _TRUSTED_TEMPLATE_RELPATHS:
        raise WorkflowControlError(
            "WORKFLOW_DEFINITION_INVALID",
            f"Unknown starter template ID '{template_id}'. Only reviewed built-in templates are allowed.",
        )

    root = (project_root or resolve_project_root()).resolve()
    rel = _TRUSTED_TEMPLATE_RELPATHS[template_id]
    path = (root / rel).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", "Template resolved outside project root.") from exc

    if not path.is_file():
        raise WorkflowControlError(
            "WORKFLOW_DEFINITION_INVALID",
            f"Reviewed template file '{rel.as_posix()}' is missing.",
        )

    raw = path.read_bytes()
    if len(raw) > MAX_TEMPLATE_BYTES:
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Template '{template_id}' exceeds size limit.")
    try:
        return raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise WorkflowControlError("WORKFLOW_DEFINITION_INVALID", f"Template '{template_id}' is not valid UTF-8.") from exc
