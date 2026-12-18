"""Trusted read-only command handlers for Part 8.1 UIA screen observation."""

from __future__ import annotations

from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)
from jarvis_lite.vision import ScreenObserverService
from jarvis_lite.vision.models import ObservationStatus


def _get_or_create_observer(context: CommandContext) -> ScreenObserverService:
    svc = context.services.get("vision_observer")
    if isinstance(svc, ScreenObserverService):
        return svc
    cfg = context.config_manager.get_config()
    svc = ScreenObserverService(config=cfg, browser_service=context.services.get("browser"))
    context.services["vision_observer"] = svc
    return svc


def _session_id(context: CommandContext) -> str:
    sm = getattr(context, "session_manager", None)
    if sm is not None and getattr(sm, "session_id", ""):
        return str(sm.session_id)
    return "default"


def handle_vision_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    st = svc.get_status()
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.status",
        status=CommandResultStatus.SUCCESS,
        message=f"Screen Observation: enabled={st['enabled']}, backend={st['backend']}, uia_available={st['uia_available']}.",
        data=st,
    )


def handle_vision_inspect_active_window(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    max_depth = None
    max_elements = None
    for arg in getattr(parsed, "arguments", ()):
        if arg.isdigit():
            if max_depth is None:
                max_depth = int(arg)
            elif max_elements is None:
                max_elements = int(arg)
    obs = svc.inspect_active_window(
        session_id=_session_id(context),
        request_id=context.request.request_id,
        max_depth=max_depth,
        max_elements=max_elements,
        cancel_event=context.cancellation_token,
    )
    ok = obs.status.value in {"OBSERVED", "PARTIALLY_OBSERVED"}
    st = CommandResultStatus.SUCCESS if ok else (
        CommandResultStatus.NOT_AVAILABLE if obs.error_code == "OBSERVATION_DISABLED" else CommandResultStatus.FAILED
    )
    msg = (
        f"Observed active window '{obs.safe_window_title}' ({obs.retained_element_count} controls, complete={obs.complete})."
        if ok
        else f"Observation status={obs.status.value}: {obs.error_message}"
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.inspect_active_window",
        status=st,
        message=msg,
        data=obs.to_safe_dict(),
        error_code=obs.error_code,
    )


def handle_vision_list_controls(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    args_list = list(getattr(parsed, "arguments", ()))
    ct_filter = args_list[0] if args_list else None
    visible_only = "--visible" in set(parsed.flags)
    obs, items = svc.list_controls(
        session_id=_session_id(context),
        control_type=ct_filter,
        visible_only=visible_only,
    )
    if obs is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="vision.list_controls",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="No active session observation available. Run 'Inspect active window' first.",
            error_code="ELEMENT_NOT_AVAILABLE",
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.list_controls",
        status=CommandResultStatus.SUCCESS,
        message=f"Listed {len(items)} control(s) from observation {obs.observation_id}.",
        data={
            "observation_id": obs.observation_id,
            "count": len(items),
            "controls": [el.to_safe_dict() for el in items],
        },
    )


def handle_vision_inspect_control(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    args_list = list(getattr(parsed, "arguments", ()))
    if not args_list:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="vision.inspect_control",
            status=CommandResultStatus.INVALID_ARGUMENT,
            message="Provide an element reference such as E001.",
            error_code="INVALID_ARGUMENT",
        )
    ref_id = args_list[0].strip().upper()
    ok, status, el, msg = svc.inspect_control(
        session_id=_session_id(context),
        element_reference=ref_id,
        revalidate_foreground=True,
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.inspect_control",
        status=CommandResultStatus.SUCCESS if ok else CommandResultStatus.FAILED,
        message=msg,
        data={"status": status.value, "element": el.to_safe_dict() if el else None},
        error_code=None if ok else status.value,
    )


def handle_vision_refresh_observation(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return handle_vision_inspect_active_window(context, parsed)


def handle_vision_clear_observation_context(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    cleared = svc.clear_context(session_id=_session_id(context))
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.clear_observation_context",
        status=CommandResultStatus.SUCCESS,
        message=f"Cleared {cleared['observations_cleared']} observation(s) and {cleared['references_cleared']} reference(s).",
        data=cleared,
    )


def handle_vision_browser_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    if context.services.get("browser") is not None:
        svc.attach_browser_service(context.services.get("browser"))
    st = svc.browser_view.get_status()
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.browser.status",
        status=CommandResultStatus.SUCCESS,
        message=f"Browser Observation: enabled={st['enabled']}, managed_running={st['managed_browser_running']}.",
        data=st,
    )


def handle_vision_browser_inspect_page(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    if context.services.get("browser") is not None:
        svc.attach_browser_service(context.services.get("browser"))
    obs = svc.browser_view.observe_current_page(
        session_id=_session_id(context),
        request_id=context.request.request_id,
        cancel_event=context.cancellation_token,
    )
    ok = obs.status.value in {"OBSERVED", "PARTIALLY_OBSERVED"}
    st = CommandResultStatus.SUCCESS if ok else (
        CommandResultStatus.NOT_AVAILABLE if obs.error_code == "OBSERVATION_DISABLED" else CommandResultStatus.FAILED
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.browser.inspect_page",
        status=st,
        message=f"Browser page observation status={obs.status.value} ({obs.retained_element_count} elements).",
        data=obs.to_safe_dict(),
        error_code=obs.error_code,
    )


def handle_vision_browser_list_role(
    context: CommandContext,
    parsed: ParsedCommand,
    *,
    fixed_role: str | None = None,
    command_id: str = "vision.browser.list_controls",
) -> CommandResult:
    svc = _get_or_create_observer(context)
    args_list = list(getattr(parsed, "arguments", ()))
    role_filter = fixed_role or (args_list[0] if args_list else None)
    obs, items = svc.browser_view.list_elements(session_id=_session_id(context), role=role_filter)
    if obs is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id=command_id,
            status=CommandResultStatus.NOT_AVAILABLE,
            message="No active browser observation available. Run 'Inspect current browser page' first.",
            error_code="ELEMENT_NOT_AVAILABLE",
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id=command_id,
        status=CommandResultStatus.SUCCESS,
        message=f"Listed {len(items)} browser element(s) from observation {obs.observation_id}.",
        data={"observation_id": obs.observation_id, "elements": [e.to_safe_dict() for e in items]},
    )


def handle_vision_browser_list_headings(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return handle_vision_browser_list_role(context, parsed, fixed_role="HEADING", command_id="vision.browser.list_headings")


def handle_vision_browser_list_links(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    return handle_vision_browser_list_role(context, parsed, fixed_role="LINK", command_id="vision.browser.list_links")


def handle_vision_browser_list_results(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    obs = svc.browser_view.store.get_latest(_session_id(context))
    if obs is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="vision.browser.list_results",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="No active browser observation available.",
            error_code="ELEMENT_NOT_AVAILABLE",
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.browser.list_results",
        status=CommandResultStatus.SUCCESS,
        message=f"Listed {len(obs.search_results)} verified search result(s).",
        data={"observation_id": obs.observation_id, "search_results": list(obs.search_results)},
    )


def handle_vision_browser_inspect_element(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    if context.services.get("browser") is not None:
        svc.attach_browser_service(context.services.get("browser"))
    args_list = list(getattr(parsed, "arguments", ()))
    if not args_list:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="vision.browser.inspect_element",
            status=CommandResultStatus.INVALID_ARGUMENT,
            message="Provide a browser element reference such as B001.",
            error_code="INVALID_ARGUMENT",
        )
    ref_id = args_list[0].strip().upper()
    ok, status, el, msg = svc.browser_view.inspect_element(
        session_id=_session_id(context),
        element_reference=ref_id,
        revalidate_live=True,
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.browser.inspect_element",
        status=CommandResultStatus.SUCCESS if ok else CommandResultStatus.FAILED,
        message=msg,
        data={"status": status.value, "element": el.to_safe_dict() if el else None},
        error_code=None if ok else status.value,
    )


def handle_vision_browser_clear(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    cleared = svc.browser_view.clear_context(session_id=_session_id(context))
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.browser.clear_observation",
        status=CommandResultStatus.SUCCESS,
        message=f"Cleared {cleared['observations_cleared']} browser observation(s) and {cleared['references_cleared']} reference(s).",
        data=cleared,
    )


def handle_vision_ocr_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    st = svc.ocr.get_status()
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.ocr.status",
        status=CommandResultStatus.SUCCESS,
        message=(
            f"OCR enabled={st['ocr_enabled']}, capture_enabled={st['capture_enabled']}, "
            f"capture_deps={st['capture_dependencies_available']}, "
            f"tesseract={st['tesseract_runtime'].get('available')}, "
            f"tessdata={st['tessdata_assets'].get('available')}."
        ),
        data=st,
    )


def handle_vision_ocr_read_active_window(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    args_list = list(getattr(parsed, "arguments", ()))
    language = args_list[0].strip() if args_list else ""
    obs = svc.inspect_active_window_ocr(
        session_id=_session_id(context),
        request_id=context.request.request_id,
        language=language,
        require_enabled=True,
    )
    ok = obs.status == ObservationStatus.OBSERVED
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.ocr.read_active_window",
        status=CommandResultStatus.SUCCESS if ok else CommandResultStatus.FAILED,
        message=f"OCR observed {obs.word_count} word(s) across {obs.line_count} line(s)."
        if ok
        else (obs.error_message or "OCR observation failed."),
        data=obs.to_safe_dict(),
        error_code=obs.error_code if not ok else None,
    )


def handle_vision_ocr_list_words(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    obs, words = svc.list_ocr_words(session_id=_session_id(context))
    if obs is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="vision.ocr.list_words",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="No active OCR observation available in this session.",
            error_code="REFERENCE_EXPIRED",
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.ocr.list_words",
        status=CommandResultStatus.SUCCESS,
        message=f"Listed {len(words)} OCR word(s).",
        data={"observation_id": obs.observation_id, "words": [w.to_safe_dict() for w in words]},
    )


def handle_vision_ocr_list_lines(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    obs, lines = svc.list_ocr_lines(session_id=_session_id(context))
    if obs is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="vision.ocr.list_lines",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="No active OCR observation available in this session.",
            error_code="REFERENCE_EXPIRED",
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.ocr.list_lines",
        status=CommandResultStatus.SUCCESS,
        message=f"Listed {len(lines)} OCR line(s).",
        data={"observation_id": obs.observation_id, "lines": [ln.to_safe_dict() for ln in lines]},
    )


def handle_vision_ocr_inspect_reference(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    args_list = list(getattr(parsed, "arguments", ()))
    if not args_list:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="vision.ocr.inspect_reference",
            status=CommandResultStatus.INVALID_ARGUMENT,
            message="Provide an OCR reference such as O001 or OL001.",
            error_code="INVALID_ARGUMENT",
        )
    ref_id = args_list[0].strip().upper()
    ok, status, entry, msg = svc.inspect_ocr_reference(
        session_id=_session_id(context),
        reference_id=ref_id,
        revalidate_foreground=True,
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.ocr.inspect_reference",
        status=CommandResultStatus.SUCCESS if ok else CommandResultStatus.FAILED,
        message=msg,
        data={
            "status": status.value,
            "reference": {
                "reference_id": entry.reference_id,
                "kind": entry.kind,
                "safe_display_text": entry.safe_display_text,
                "engine_confidence": entry.engine_confidence,
                "original_image_bounds": entry.original_image_bounds.to_dict(),
                "physical_screen_bounds": entry.physical_screen_bounds.to_dict() if entry.physical_screen_bounds else None,
            }
            if entry
            else None,
        },
        error_code=None if ok else status.value,
    )


def handle_vision_ocr_clear(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    cleared = svc.ocr.clear_context(session_id=_session_id(context))
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.ocr.clear_observation",
        status=CommandResultStatus.SUCCESS,
        message=f"Cleared {cleared['removed_references']} OCR reference(s).",
        data=cleared,
    )


def handle_vision_find_target(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    args_list = list(getattr(parsed, "arguments", ()))
    query = " ".join(args_list).strip() or getattr(context.request, "original_text", "").strip()
    res = svc.interaction.find_target(
        query,
        session_id=_session_id(context),
        request_id=context.request.request_id,
    )
    ok = res.selected_target is not None
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.target.find",
        status=CommandResultStatus.SUCCESS if ok else CommandResultStatus.FAILED,
        message=res.clarification_message
        if res.clarification_needed
        else (
            f"Sir, {res.selected_target.candidate.safe_name or res.selected_target.target_reference} mil gaya hai ({res.selected_target.target_reference})."
            if ok and res.selected_target and res.selected_target.candidate
            else (res.error_message or "No matching target found.")
        ),
        data=res.to_safe_dict(),
        error_code=res.error_code if not ok else None,
    )


def handle_vision_inspect_target(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    from jarvis_lite.vision.targeting.errors import ScreenTargetingError

    svc = _get_or_create_observer(context)
    args_list = list(getattr(parsed, "arguments", ()))
    if not args_list:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="vision.target.inspect",
            status=CommandResultStatus.INVALID_ARGUMENT,
            message="Provide a target reference such as T001.",
            error_code="INVALID_ARGUMENT",
        )
    ref = args_list[0].strip().upper()
    try:
        rec = svc.interaction.inspect_target(session_id=_session_id(context), target_reference=ref)
        return CommandResult(
            request_id=context.request.request_id,
            command_id="vision.target.inspect",
            status=CommandResultStatus.SUCCESS,
            message=f"Target {rec.target_reference}: {rec.expected_effect} (risk={rec.risk_tier.value}).",
            data=rec.to_safe_dict(),
        )
    except ScreenTargetingError as exc:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="vision.target.inspect",
            status=CommandResultStatus.FAILED,
            message=exc.message,
            error_code=exc.code,
        )


def handle_vision_preview_target(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    from jarvis_lite.vision.targeting.errors import ScreenTargetingError

    svc = _get_or_create_observer(context)
    args_list = list(getattr(parsed, "arguments", ()))
    if not args_list:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="vision.target.preview",
            status=CommandResultStatus.INVALID_ARGUMENT,
            message="Provide a target reference such as T001.",
            error_code="INVALID_ARGUMENT",
        )
    ref = args_list[0].strip().upper()
    try:
        prev = svc.interaction.preview_action(session_id=_session_id(context), target_reference=ref)
        return CommandResult(
            request_id=context.request.request_id,
            command_id="vision.target.preview",
            status=CommandResultStatus.SUCCESS,
            message=f"Preview {prev.target_reference}: {prev.expected_effect} (risk={prev.risk_tier.value}).",
            data=prev.to_dict(),
        )
    except ScreenTargetingError as exc:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="vision.target.preview",
            status=CommandResultStatus.FAILED,
            message=exc.message,
            error_code=exc.code,
        )


def handle_vision_clear_targets(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    cleared = svc.interaction.clear_session(session_id=_session_id(context))
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.target.clear",
        status=CommandResultStatus.SUCCESS,
        message=f"Cleared {cleared['cleared_targets']} target selection(s).",
        data=cleared,
    )


def handle_vision_verification_status(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    from jarvis_lite.vision.diagnostics import collect_vision_diagnostics

    cfg = context.config_manager.get_config()
    diag = collect_vision_diagnostics(config=cfg)
    ver = diag.get("verification", {})
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.verification.status",
        status=CommandResultStatus.SUCCESS,
        message=(
            f"Screen verification enabled={ver.get('enabled')}, "
            f"retries={ver.get('maximum_mutation_retries')}, "
            f"timeout_s={ver.get('verification_timeout_seconds')}."
        ),
        data={"verification": ver, "limitations": diag.get("limitations", {})},
    )


def handle_vision_last_action_result(context: CommandContext, _parsed: ParsedCommand) -> CommandResult:
    svc = _get_or_create_observer(context)
    receipt = svc.interaction.get_last_receipt(_session_id(context))
    if receipt is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="vision.verification.last_result",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="No screen action receipt recorded in this session yet.",
            error_code="NOT_AVAILABLE",
        )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="vision.verification.last_result",
        status=CommandResultStatus.SUCCESS,
        message=f"Last action {receipt.target_reference}: {receipt.verification_status} ({receipt.observed_postcondition}).",
        data=receipt.to_dict(),
    )
