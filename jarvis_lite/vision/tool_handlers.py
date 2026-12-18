"""Canonical ToolExecutor handlers for Part 8.1 read-only vision.* tools."""

from __future__ import annotations

from typing import Any

from jarvis_lite.tools.contracts import (
    ActionResult,
    ActionResultStatus,
    ToolRequest,
    VerificationEvidence,
)
from jarvis_lite.vision import ScreenObserverService
from jarvis_lite.vision.models import ObservationStatus


def _get_observer(ctx: Any) -> ScreenObserverService:
    svc = ctx.services.get("vision_observer")
    if isinstance(svc, ScreenObserverService):
        return svc
    cfg = ctx.config_manager.get_config() if ctx.config_manager is not None else None
    if cfg is None:
        from jarvis_lite.config.manager import ConfigurationManager

        cfg = ConfigurationManager().load().config
    svc = ScreenObserverService(config=cfg, browser_service=ctx.services.get("browser"))
    ctx.services["vision_observer"] = svc
    return svc


def handle_vision_status_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    st = svc.get_status()
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED,
        message=f"Screen observation enabled={st['enabled']}, uia_available={st['uia_available']}.",
        data=st,
        verification=VerificationEvidence(verified=True, method="DIAGNOSTICS_READ", summary="UIA status collected."),
    )


def handle_vision_inspect_active_window_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    obs = svc.inspect_active_window(
        session_id=request.session_id or "default",
        request_id=request.request_id,
        max_depth=request.arguments.get("max_depth"),
        max_elements=request.arguments.get("max_elements"),
        cancel_event=ctx.cancellation_token,
    )
    ok = obs.status.value in {"OBSERVED", "PARTIALLY_OBSERVED"}
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED if ok else ActionResultStatus.FAILED,
        message=f"Observation status={obs.status.value} ({obs.retained_element_count} elements).",
        data=obs.to_safe_dict(),
        error_code=obs.error_code,
        verification=VerificationEvidence(verified=ok, method="UIA_CONTROL_VIEW", summary=obs.status.value),
    )


def handle_vision_list_controls_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    obs, items = svc.list_controls(
        session_id=request.session_id or "default",
        control_type=request.arguments.get("control_type"),
        visible_only=bool(request.arguments.get("visible_only", False)),
    )
    if obs is None:
        return ActionResult(
            request_id=request.request_id,
            tool_id=request.tool_id,
            status=ActionResultStatus.FAILED,
            message="No active observation in session.",
            error_code="ELEMENT_NOT_AVAILABLE",
        )
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED,
        message=f"Listed {len(items)} observed controls.",
        data={"observation_id": obs.observation_id, "controls": [e.to_safe_dict() for e in items]},
        verification=VerificationEvidence(verified=True, method="SESSION_SNAPSHOT", summary=f"{len(items)} controls"),
    )


def handle_vision_inspect_control_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    ref = str(request.arguments.get("element_reference", "")).strip().upper()
    ok, status, el, msg = svc.inspect_control(
        session_id=request.session_id or "default",
        element_reference=ref,
        revalidate_foreground=True,
    )
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED if ok else ActionResultStatus.FAILED,
        message=msg,
        data={"status": status.value, "element": el.to_safe_dict() if el else None},
        error_code=None if ok else status.value,
        verification=VerificationEvidence(verified=ok, method="REFERENCE_REVALIDATION", summary=status.value),
    )


def handle_vision_clear_context_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    cleared = svc.clear_context(session_id=request.session_id or "default")
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED,
        message="Cleared session observation context.",
        data=cleared,
        verification=VerificationEvidence(verified=True, method="SESSION_CLEAR", summary="Context cleared"),
    )


def handle_vision_browser_status_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    if ctx.services.get("browser") is not None:
        svc.attach_browser_service(ctx.services.get("browser"))
    st = svc.browser_view.get_status()
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED,
        message=f"Browser observation enabled={st['enabled']}, managed_running={st['managed_browser_running']}.",
        data=st,
        verification=VerificationEvidence(verified=True, method="DIAGNOSTICS_READ", summary="Browser observation status"),
    )


def handle_vision_browser_inspect_page_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    if ctx.services.get("browser") is not None:
        svc.attach_browser_service(ctx.services.get("browser"))
    obs = svc.browser_view.observe_current_page(
        session_id=request.session_id or "default",
        request_id=request.request_id,
        max_elements=request.arguments.get("maximum_elements"),
        cancel_event=ctx.cancellation_token,
    )
    ok = obs.status.value in {"OBSERVED", "PARTIALLY_OBSERVED"}
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED if ok else ActionResultStatus.FAILED,
        message=f"Browser observation status={obs.status.value} ({obs.retained_element_count} elements).",
        data=obs.to_safe_dict(),
        error_code=obs.error_code,
        verification=VerificationEvidence(verified=ok, method="BROWSER_DOM_OBSERVATION", summary=obs.status.value),
    )


def handle_vision_browser_list_role_tool(
    request: ToolRequest,
    ctx: Any,
    *,
    fixed_role: str | None = None,
) -> ActionResult:
    svc = _get_observer(ctx)
    role_arg = fixed_role or request.arguments.get("role")
    obs, items = svc.browser_view.list_elements(
        session_id=request.session_id or "default",
        role=role_arg,
    )
    if obs is None:
        return ActionResult(
            request_id=request.request_id,
            tool_id=request.tool_id,
            status=ActionResultStatus.FAILED,
            message="No active browser observation in session.",
            error_code="ELEMENT_NOT_AVAILABLE",
        )
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED,
        message=f"Listed {len(items)} browser element(s).",
        data={"observation_id": obs.observation_id, "elements": [e.to_safe_dict() for e in items]},
        verification=VerificationEvidence(verified=True, method="SESSION_SNAPSHOT", summary=f"{len(items)} elements"),
    )


def handle_vision_browser_list_headings_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    return handle_vision_browser_list_role_tool(request, ctx, fixed_role="HEADING")


def handle_vision_browser_list_links_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    return handle_vision_browser_list_role_tool(request, ctx, fixed_role="LINK")


def handle_vision_browser_list_results_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    obs = svc.browser_view.store.get_latest(request.session_id or "default")
    if obs is None:
        return ActionResult(
            request_id=request.request_id,
            tool_id=request.tool_id,
            status=ActionResultStatus.FAILED,
            message="No active browser observation in session.",
            error_code="ELEMENT_NOT_AVAILABLE",
        )
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED,
        message=f"Listed {len(obs.search_results)} verified search result(s).",
        data={"observation_id": obs.observation_id, "search_results": list(obs.search_results)},
        verification=VerificationEvidence(verified=True, method="SEARCH_RESULT_SNAPSHOT", summary=f"{len(obs.search_results)} results"),
    )


def handle_vision_browser_inspect_element_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    if ctx.services.get("browser") is not None:
        svc.attach_browser_service(ctx.services.get("browser"))
    ref = str(request.arguments.get("element_reference", "")).strip().upper()
    ok, status, el, msg = svc.browser_view.inspect_element(
        session_id=request.session_id or "default",
        element_reference=ref,
        revalidate_live=True,
    )
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED if ok else ActionResultStatus.FAILED,
        message=msg,
        data={"status": status.value, "element": el.to_safe_dict() if el else None},
        error_code=None if ok else status.value,
        verification=VerificationEvidence(verified=ok, method="BROWSER_REFERENCE_REVALIDATION", summary=status.value),
    )


def handle_vision_browser_clear_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    cleared = svc.browser_view.clear_context(session_id=request.session_id or "default")
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED,
        message="Cleared session browser observation context.",
        data=cleared,
        verification=VerificationEvidence(verified=True, method="SESSION_CLEAR", summary="Browser context cleared"),
    )


def handle_vision_ocr_status_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    status = svc.ocr.get_status()
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED,
        message="Collected read-only screenshot capture and offline OCR status.",
        data=status,
        verification=VerificationEvidence(verified=True, method="DIAGNOSTIC_PROBE", summary="OCR status"),
    )


def handle_vision_ocr_inspect_active_window_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    language = str(request.arguments.get("language", "") or "").strip()
    psm_raw = request.arguments.get("psm")
    psm = int(psm_raw) if psm_raw is not None else None
    preprocess_mode = str(request.arguments.get("preprocess_mode", "") or "").strip()
    obs = svc.inspect_active_window_ocr(
        session_id=request.session_id or "default",
        request_id=request.request_id,
        language=language,
        psm=psm,
        preprocess_mode=preprocess_mode,
        cancel_event=getattr(ctx, "cancel_event", None),
        require_enabled=True,
    )
    ok = obs.status == ObservationStatus.OBSERVED
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED if ok else ActionResultStatus.FAILED,
        message=f"OCR observed {obs.word_count} word(s) across {obs.line_count} line(s)."
        if ok
        else (obs.error_message or "Active-window OCR observation failed."),
        data=obs.to_safe_dict(),
        error_code=obs.error_code if not ok else None,
        verification=VerificationEvidence(
            verified=ok,
            method="TESSERACT_OCR_OBSERVATION",
            summary=f"{obs.word_count} words" if ok else (obs.error_code or "FAILED"),
        ),
    )


def handle_vision_ocr_inspect_approved_region_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    from jarvis_lite.vision.models import PhysicalBounds

    svc = _get_observer(ctx)
    try:
        left = int(request.arguments["left"])
        top = int(request.arguments["top"])
        right = int(request.arguments["right"])
        bottom = int(request.arguments["bottom"])
    except (KeyError, TypeError, ValueError):
        return ActionResult(
            request_id=request.request_id,
            tool_id=request.tool_id,
            status=ActionResultStatus.FAILED,
            message="Approved region requires integer left, top, right, bottom coordinates.",
            error_code="REGION_INVALID",
        )
    language = str(request.arguments.get("language", "") or "").strip()
    psm_raw = request.arguments.get("psm")
    psm = int(psm_raw) if psm_raw is not None else None
    preprocess_mode = str(request.arguments.get("preprocess_mode", "") or "").strip()
    obs = svc.inspect_approved_region_ocr(
        approved_region=PhysicalBounds(left=left, top=top, right=right, bottom=bottom),
        session_id=request.session_id or "default",
        request_id=request.request_id,
        language=language,
        psm=psm,
        preprocess_mode=preprocess_mode,
        cancel_event=getattr(ctx, "cancel_event", None),
        require_enabled=True,
    )
    ok = obs.status == ObservationStatus.OBSERVED
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED if ok else ActionResultStatus.FAILED,
        message=f"Region OCR observed {obs.word_count} word(s)."
        if ok
        else (obs.error_message or "Approved-region OCR observation failed."),
        data=obs.to_safe_dict(),
        error_code=obs.error_code if not ok else None,
        verification=VerificationEvidence(
            verified=ok,
            method="TESSERACT_OCR_REGION",
            summary=f"{obs.word_count} words" if ok else (obs.error_code or "FAILED"),
        ),
    )


def handle_vision_ocr_list_words_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    min_conf_raw = request.arguments.get("min_confidence")
    min_conf = float(min_conf_raw) if min_conf_raw is not None else None
    obs, items = svc.list_ocr_words(
        session_id=request.session_id or "default",
        min_confidence=min_conf,
    )
    if obs is None:
        return ActionResult(
            request_id=request.request_id,
            tool_id=request.tool_id,
            status=ActionResultStatus.FAILED,
            message="No active OCR observation in session.",
            error_code="REFERENCE_EXPIRED",
        )
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED,
        message=f"Listed {len(items)} OCR word(s).",
        data={"observation_id": obs.observation_id, "words": [w.to_safe_dict() for w in items]},
        verification=VerificationEvidence(verified=True, method="SESSION_SNAPSHOT", summary=f"{len(items)} words"),
    )


def handle_vision_ocr_list_lines_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    obs, items = svc.list_ocr_lines(session_id=request.session_id or "default")
    if obs is None:
        return ActionResult(
            request_id=request.request_id,
            tool_id=request.tool_id,
            status=ActionResultStatus.FAILED,
            message="No active OCR observation in session.",
            error_code="REFERENCE_EXPIRED",
        )
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED,
        message=f"Listed {len(items)} OCR line(s).",
        data={"observation_id": obs.observation_id, "lines": [ln.to_safe_dict() for ln in items]},
        verification=VerificationEvidence(verified=True, method="SESSION_SNAPSHOT", summary=f"{len(items)} lines"),
    )


def handle_vision_ocr_inspect_reference_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    ref = str(request.arguments.get("reference_id", "")).strip().upper()
    ok, status, entry, msg = svc.inspect_ocr_reference(
        session_id=request.session_id or "default",
        reference_id=ref,
        revalidate_foreground=True,
    )
    entry_dict = None
    if entry is not None:
        entry_dict = {
            "reference_id": entry.reference_id,
            "kind": entry.kind,
            "safe_display_text": entry.safe_display_text,
            "engine_confidence": entry.engine_confidence,
            "confidence_category": entry.confidence_category.value,
            "original_image_bounds": entry.original_image_bounds.to_dict(),
            "physical_screen_bounds": entry.physical_screen_bounds.to_dict() if entry.physical_screen_bounds else None,
        }
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED if ok else ActionResultStatus.FAILED,
        message=msg,
        data={"status": status.value, "reference": entry_dict},
        error_code=None if ok else status.value,
        verification=VerificationEvidence(verified=ok, method="OCR_REFERENCE_REVALIDATION", summary=status.value),
    )


def handle_vision_ocr_clear_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    cleared = svc.ocr.clear_context(session_id=request.session_id or "default")
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED,
        message="Cleared session OCR observation context.",
        data=cleared,
        verification=VerificationEvidence(verified=True, method="SESSION_CLEAR", summary="OCR context cleared"),
    )


def handle_vision_find_target_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    query = str(request.arguments.get("query", "") or "").strip()
    if not query:
        return ActionResult(
            request_id=request.request_id,
            tool_id=request.tool_id,
            status=ActionResultStatus.FAILED,
            message="Provide a natural-language target query or element reference.",
            error_code="INVALID_ARGUMENT",
        )
    res = svc.interaction.find_target(
        query,
        session_id=request.session_id or "default",
        request_id=request.request_id,
        cancel_event=getattr(ctx, "cancel_event", None),
    )
    ok = res.selected_target is not None
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED if ok else ActionResultStatus.FAILED,
        message=res.clarification_message
        if res.clarification_needed
        else (
            f"Selected target {res.selected_target.target_reference}: {res.selected_target.expected_effect}."
            if ok
            else (res.error_message or "No eligible target found.")
        ),
        data=res.to_safe_dict(),
        error_code=res.error_code if not ok else None,
        verification=VerificationEvidence(
            verified=ok,
            method="SEMANTIC_TARGET_DISCOVERY",
            summary=res.lifecycle_state.value,
        ),
    )


def handle_vision_inspect_target_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    from jarvis_lite.vision.targeting.errors import ScreenTargetingError

    svc = _get_observer(ctx)
    ref = str(request.arguments.get("target_reference", "")).strip().upper()
    try:
        rec = svc.interaction.inspect_target(session_id=request.session_id or "default", target_reference=ref)
        return ActionResult(
            request_id=request.request_id,
            tool_id=request.tool_id,
            status=ActionResultStatus.VERIFIED,
            message=f"Inspected target {rec.target_reference} ({rec.source_backend}).",
            data=rec.to_safe_dict(),
            verification=VerificationEvidence(verified=True, method="TARGET_SNAPSHOT", summary=rec.target_reference),
        )
    except ScreenTargetingError as exc:
        return ActionResult(
            request_id=request.request_id,
            tool_id=request.tool_id,
            status=ActionResultStatus.FAILED,
            message=exc.message,
            error_code=exc.code,
        )


def handle_vision_preview_action_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    from jarvis_lite.vision.targeting.errors import ScreenTargetingError

    svc = _get_observer(ctx)
    ref = str(request.arguments.get("target_reference", "")).strip().upper()
    try:
        preview = svc.interaction.preview_action(session_id=request.session_id or "default", target_reference=ref)
        return ActionResult(
            request_id=request.request_id,
            tool_id=request.tool_id,
            status=ActionResultStatus.VERIFIED,
            message=f"Action preview ready for {preview.target_reference}: {preview.expected_effect}.",
            data=preview.to_dict(),
            verification=VerificationEvidence(verified=True, method="ACTION_PREVIEW", summary=preview.risk_tier.value),
        )
    except ScreenTargetingError as exc:
        return ActionResult(
            request_id=request.request_id,
            tool_id=request.tool_id,
            status=ActionResultStatus.FAILED,
            message=exc.message,
            error_code=exc.code,
        )


def _execute_target_tool(request: ToolRequest, ctx: Any, *, requested_action: str) -> ActionResult:
    svc = _get_observer(ctx)
    ref = str(request.arguments.get("target_reference", "")).strip().upper()
    auth_id = str(request.arguments.get("authorization_id", "") or "").strip()
    receipt = svc.interaction.execute_target_action(
        session_id=request.session_id or "default",
        target_reference=ref,
        requested_action=requested_action,
        authorization_id=auth_id,
        dry_run=bool(getattr(request, "dry_run", False)),
        cancel_event=getattr(ctx, "cancel_event", None),
    )
    if receipt.verification_status == "DRY_RUN_COMPLETED":
        st = ActionResultStatus.DRY_RUN_COMPLETED
    elif receipt.verification_status == "VERIFIED":
        st = ActionResultStatus.VERIFIED
    elif receipt.input_submission_status == "SUBMITTED":
        st = ActionResultStatus.UNVERIFIED
    else:
        st = ActionResultStatus.FAILED
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=st,
        message=receipt.observed_postcondition or receipt.error_message,
        data=receipt.to_dict(),
        error_code=receipt.error_code,
        verification=VerificationEvidence(
            verified=(st == ActionResultStatus.VERIFIED),
            method=receipt.execution_mechanism,
            summary=receipt.verification_status,
        ),
    )


def handle_vision_click_target_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    return _execute_target_tool(request, ctx, requested_action="click")


def handle_vision_activate_target_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    return _execute_target_tool(request, ctx, requested_action="activate")


def handle_vision_clear_target_context_tool(request: ToolRequest, ctx: Any) -> ActionResult:
    svc = _get_observer(ctx)
    cleared = svc.interaction.clear_session(session_id=request.session_id or "default")
    return ActionResult(
        request_id=request.request_id,
        tool_id=request.tool_id,
        status=ActionResultStatus.VERIFIED,
        message="Cleared session target selections and authorizations.",
        data=cleared,
        verification=VerificationEvidence(verified=True, method="SESSION_CLEAR", summary="Target context cleared"),
    )
