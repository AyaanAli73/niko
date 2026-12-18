"""Command handlers for native Windows keyboard and mouse automation (Phase 02, Part 2.3)."""

from __future__ import annotations

import re

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)
from jarvis_lite.tools.apps import ApplicationToolService
from jarvis_lite.tools.input_control.executor import InputExecutor
from jarvis_lite.tools.input_control.factory import create_default_input_executor
from jarvis_lite.tools.input_control.models import (
    CoordinateSpace,
    InputActionResult,
    InputActionStatus,
    MouseButton,
)
from jarvis_lite.tools.keyboard_tools import KeyboardToolService
from jarvis_lite.tools.mouse_tools import MouseToolService

_NAMED_UI_ELEMENT_HINT = (
    "Automatic clicking on named web or screen UI elements is not implemented yet "
    "(scheduled for Phase 03/08). Use explicit desktop coordinates such as "
    "'click at 500 300' or click the current cursor position."
)
_INT_RE = re.compile(r"^-?\d+$")


def _get_input_executor(context: CommandContext) -> InputExecutor:
    existing = context.services.get("input_executor")
    if isinstance(existing, InputExecutor):
        return existing
    apps_svc = context.services.get("apps")
    app_reg = apps_svc.registry if isinstance(apps_svc, ApplicationToolService) else None
    cfg = context.config_manager.get_config()
    executor = create_default_input_executor(
        config=cfg,
        app_registry=app_reg,
        logger=context.logger,
    )
    context.services["input_executor"] = executor
    return executor


def _get_mouse_service(context: CommandContext) -> MouseToolService:
    existing = context.services.get("mouse")
    if isinstance(existing, MouseToolService):
        return existing
    cfg = context.config_manager.get_config()
    svc = MouseToolService(config=cfg, executor=_get_input_executor(context), logger=context.logger)
    context.services["mouse"] = svc
    return svc


def _get_keyboard_service(context: CommandContext) -> KeyboardToolService:
    existing = context.services.get("keyboard")
    if isinstance(existing, KeyboardToolService):
        return existing
    cfg = context.config_manager.get_config()
    svc = KeyboardToolService(config=cfg, executor=_get_input_executor(context), logger=context.logger)
    context.services["keyboard"] = svc
    return svc


def _map_input_result(
    context: CommandContext,
    command_id: str,
    res: InputActionResult,
) -> CommandResult:
    status_map = {
        InputActionStatus.SUCCESS_VERIFIED: CommandResultStatus.SUCCESS,
        InputActionStatus.INPUT_SUBMITTED: CommandResultStatus.SUCCESS,
        InputActionStatus.DRY_RUN_COMPLETED: CommandResultStatus.SUCCESS,
        InputActionStatus.PARTIAL_EXECUTION: CommandResultStatus.WARNING,
        InputActionStatus.CANCELLED: CommandResultStatus.CANCELLED,
        InputActionStatus.EMERGENCY_STOPPED: CommandResultStatus.CANCELLED,
        InputActionStatus.DISABLED: CommandResultStatus.NOT_AVAILABLE,
        InputActionStatus.UNSUPPORTED_OPERATION: CommandResultStatus.NOT_AVAILABLE,
        InputActionStatus.TARGET_NOT_FOUND: CommandResultStatus.NOT_AVAILABLE,
        InputActionStatus.TARGET_AMBIGUOUS: CommandResultStatus.INVALID_INPUT,
        InputActionStatus.INVALID_ARGUMENT: CommandResultStatus.INVALID_INPUT,
        InputActionStatus.TARGET_CHANGED: CommandResultStatus.FAILED,
        InputActionStatus.TARGET_RESTRICTED: CommandResultStatus.FAILED,
        InputActionStatus.PERMISSION_DENIED: CommandResultStatus.FAILED,
        InputActionStatus.NEEDS_CONFIRMATION: CommandResultStatus.REQUIRES_CONFIRMATION,
        InputActionStatus.TIMEOUT: CommandResultStatus.FAILED,
        InputActionStatus.CLEANUP_FAILED: CommandResultStatus.FAILED,
        InputActionStatus.FAILED: CommandResultStatus.FAILED,
    }
    return CommandResult(
        request_id=context.request.request_id,
        command_id=command_id,
        status=status_map.get(res.status, CommandResultStatus.FAILED),
        message=res.safe_message,
        data=res.to_dict(),
        warnings=list(res.warnings),
        error_code=res.error_code,
    )


def handle_mouse_position(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    svc = _get_mouse_service(context)
    res = svc.position(
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_input_result(context, "mouse.position", res)


def handle_mouse_move(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    coord_space = (
        CoordinateSpace.WINDOW_CLIENT if "--client" in parsed.flags else CoordinateSpace.DESKTOP_ABSOLUTE
    )
    args = [a for a in parsed.positional_args if a.lower() not in {"to", "at"}]
    target: str | None = None

    if len(args) >= 2 and _INT_RE.match(args[-1]) and _INT_RE.match(args[-2]):
        x, y = int(args[-2]), int(args[-1])
        prefix = [tok for tok in args[:-2] if tok.lower() not in {"in", "on"}]
        if prefix:
            target = " ".join(prefix)
    else:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="mouse.move",
            status=CommandResultStatus.INVALID_INPUT,
            message="Please specify valid X and Y coordinates, for example: 'move mouse to 500 300'.",
            error_code="INVALID_COORDINATES",
        )

    svc = _get_mouse_service(context)
    res = svc.move(
        x,
        y,
        target=target,
        coordinate_space=coord_space,
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_input_result(context, "mouse.move", res)


def handle_mouse_move_relative(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    args = [a for a in parsed.positional_args if a.lower() not in {"by", "offset"}]
    if len(args) != 2 or not (_INT_RE.match(args[0]) and _INT_RE.match(args[1])):
        return CommandResult(
            request_id=context.request.request_id,
            command_id="mouse.move_relative",
            status=CommandResultStatus.INVALID_INPUT,
            message="Please specify valid relative offsets dx and dy, for example: 'move mouse by 50 -20'.",
            error_code="INVALID_COORDINATES",
        )

    svc = _get_mouse_service(context)
    res = svc.move_relative(
        int(args[0]),
        int(args[1]),
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_input_result(context, "mouse.move_relative", res)


def _parse_click_args(
    matched_phrase: str,
    raw_args: tuple[str, ...],
    *,
    is_double: bool,
) -> tuple[MouseButton, int | None, int | None, str | None, int, str | None]:
    """Return (button, x, y, target, count, named_ui_error)."""
    button = MouseButton.LEFT
    if "right" in matched_phrase:
        button = MouseButton.RIGHT
    elif "middle" in matched_phrase:
        button = MouseButton.MIDDLE

    count = 2 if is_double else 1
    tokens = list(raw_args)
    target: str | None = None
    x: int | None = None
    y: int | None = None

    # Extract explicit "in <target>" / "on <target>" suffix if present
    for sep in ("in", "on"):
        lowers = [t.lower() for t in tokens]
        if sep in lowers:
            idx = lowers.index(sep)
            after = tokens[idx + 1 :]
            if after:
                target = " ".join(after)
            tokens = tokens[:idx]
            break

    # Extract coordinates following optional "at"
    cleaned: list[str] = []
    i = 0
    while i < len(tokens):
        low = tokens[i].lower()
        if low in {"left", "right", "middle"}:
            button = MouseButton(low.upper())
            i += 1
            continue
        if low == "twice" and not is_double:
            count = 2
            i += 1
            continue
        if (
            not is_double
            and _INT_RE.match(tokens[i])
            and i + 1 < len(tokens)
            and tokens[i + 1].lower() in {"time", "times", "baar"}
        ):
            count = int(tokens[i])
            i += 2
            continue
        if low == "at":
            i += 1
            continue
        cleaned.append(tokens[i])
        i += 1

    if len(cleaned) == 2 and _INT_RE.match(cleaned[0]) and _INT_RE.match(cleaned[1]):
        x, y = int(cleaned[0]), int(cleaned[1])
    elif cleaned:
        # Unrecognized descriptive text such as "the first youtube video" -> do not guess
        return button, None, None, target, count, _NAMED_UI_ELEMENT_HINT

    return button, x, y, target, count, None


def handle_mouse_click(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    button, x, y, target, count, ui_err = _parse_click_args(
        parsed.matched_phrase, parsed.positional_args, is_double=False
    )
    if ui_err:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="mouse.click",
            status=CommandResultStatus.NOT_IMPLEMENTED,
            message=ui_err,
            error_code="NOT_IMPLEMENTED",
        )

    svc = _get_mouse_service(context)
    res = svc.click(
        button=button,
        x=x,
        y=y,
        target=target,
        count=count,
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_input_result(context, "mouse.click", res)


def handle_mouse_double_click(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    _, x, y, target, _, ui_err = _parse_click_args(
        parsed.matched_phrase, parsed.positional_args, is_double=True
    )
    if ui_err:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="mouse.double_click",
            status=CommandResultStatus.NOT_IMPLEMENTED,
            message=ui_err,
            error_code="NOT_IMPLEMENTED",
        )

    svc = _get_mouse_service(context)
    res = svc.double_click(
        x=x,
        y=y,
        target=target,
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_input_result(context, "mouse.double_click", res)


def handle_mouse_scroll(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    direction = "down"
    steps = 3
    target: str | None = None

    tokens = list(parsed.positional_args)
    lowers = [t.lower() for t in tokens]
    for sep in ("in", "on"):
        if sep in lowers:
            idx = lowers.index(sep)
            after = tokens[idx + 1 :]
            if after:
                target = " ".join(after)
            tokens = tokens[:idx]
            break

    found_dir = False
    for tok in tokens:
        low = tok.lower()
        if low in {"up", "down", "left", "right"} and not found_dir:
            direction = low
            found_dir = True
        elif _INT_RE.match(tok):
            steps = int(tok)
        elif low in {"steps", "step"}:
            continue
        else:
            return CommandResult(
                request_id=context.request.request_id,
                command_id="mouse.scroll",
                status=CommandResultStatus.INVALID_INPUT,
                message=f"Unsupported scroll argument '{tok}'. Use 'scroll up 3' or 'scroll down 5'.",
                error_code="INVALID_SCROLL_DIRECTION",
            )

    svc = _get_mouse_service(context)
    res = svc.scroll(
        direction=direction,
        steps=steps,
        target=target,
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_input_result(context, "mouse.scroll", res)


def handle_mouse_drag(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    coords = [a for a in parsed.positional_args if a.lower() not in {"from", "to", "at"}]
    if len(coords) != 4 or not all(_INT_RE.match(c) for c in coords):
        return CommandResult(
            request_id=context.request.request_id,
            command_id="mouse.drag",
            status=CommandResultStatus.INVALID_INPUT,
            message="Please provide start and end coordinates: 'drag mouse from 300 300 to 500 300'.",
            error_code="INVALID_COORDINATES",
        )

    svc = _get_mouse_service(context)
    res = svc.drag(
        int(coords[0]),
        int(coords[1]),
        int(coords[2]),
        int(coords[3]),
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_input_result(context, "mouse.drag", res)


def handle_keyboard_press(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    tokens = list(parsed.positional_args)
    target = ""
    key = ""
    count = 1

    lowers = [t.lower() for t in tokens]
    if "in" in lowers or "on" in lowers:
        sep_idx = lowers.index("in") if "in" in lowers else lowers.index("on")
        key_part = tokens[:sep_idx]
        target = " ".join(tokens[sep_idx + 1 :]).strip()
        if key_part:
            key = key_part[0]
            if len(key_part) >= 2 and _INT_RE.match(key_part[1]):
                count = int(key_part[1])
    elif len(tokens) >= 2:
        # From structured parser: (target, key[, count])
        target = tokens[0]
        key = tokens[1]
        if len(tokens) >= 3 and _INT_RE.match(tokens[2]):
            count = int(tokens[2])
    elif len(tokens) == 1:
        key = tokens[0]

    if not key:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="keyboard.press",
            status=CommandResultStatus.INVALID_INPUT,
            message="Specify a key and verified target, for example: 'press enter in notepad'.",
            error_code="INVALID_KEY",
        )

    svc = _get_keyboard_service(context)
    res = svc.press(
        key,
        target=target,
        count=count,
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    cmd_id = "keyboard.repeat" if count > 1 else "keyboard.press"
    return _map_input_result(context, cmd_id, res)


def handle_keyboard_repeat(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    res = handle_keyboard_press(context, parsed)
    return CommandResult(
        request_id=res.request_id,
        command_id="keyboard.repeat",
        status=res.status,
        message=res.message,
        data=res.data,
        warnings=res.warnings,
        error_code=res.error_code,
        duration_ms=res.duration_ms,
        presentation_action=res.presentation_action,
    )


def handle_keyboard_shortcut(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    tokens = list(parsed.positional_args)
    shortcut_spec = ""
    target = ""

    lowers = [t.lower() for t in tokens]
    if "in" in lowers or "on" in lowers:
        sep_idx = lowers.index("in") if "in" in lowers else lowers.index("on")
        shortcut_spec = "+".join(tokens[:sep_idx]) if len(tokens[:sep_idx]) > 1 else (tokens[0] if tokens[:sep_idx] else "")
        target = " ".join(tokens[sep_idx + 1 :]).strip()
    elif len(tokens) >= 2:
        # Structured parser passes (target, shortcut)
        target = tokens[0]
        shortcut_spec = tokens[1]
    elif len(tokens) == 1:
        shortcut_spec = tokens[0]

    if not shortcut_spec:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="keyboard.shortcut",
            status=CommandResultStatus.INVALID_INPUT,
            message="Specify an approved shortcut and target, e.g. 'press ctrl+c in notepad'.",
            error_code="PROHIBITED_SHORTCUT",
        )

    svc = _get_keyboard_service(context)
    res = svc.shortcut(
        shortcut_spec,
        target=target,
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_input_result(context, "keyboard.shortcut", res)


def handle_keyboard_type_text(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    dry_run = "--dry-run" in parsed.flags
    tokens = list(parsed.positional_args)
    target = ""
    text = ""

    if len(tokens) >= 3 and "into" in [t.lower() for t in tokens]:
        idx = [t.lower() for t in tokens].index("into")
        text = " ".join(tokens[:idx])
        target = " ".join(tokens[idx + 1 :]).strip()
    elif len(tokens) == 2:
        # Structured parser extracts exact (target, text)
        target, text = tokens[0], tokens[1]
    elif len(tokens) == 1:
        text = tokens[0]

    svc = _get_keyboard_service(context)
    res = svc.type_text(
        text,
        target=target,
        dry_run=dry_run,
        session_id=context.session_manager.session_id,
        input_source=context.request.input_source.value,
        cancellation_token=context.cancellation_token,
    )
    return _map_input_result(context, "keyboard.type_text", res)


def handle_automation_stop(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    svc = _get_mouse_service(context)
    res = svc.stop()
    return _map_input_result(context, "automation.stop", res)
