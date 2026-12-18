"""Canonical catalog mapping all verified Phase 01 & Phase 02 services into ToolDefinitions."""

from __future__ import annotations

import logging
from typing import Any

from diagnostics.hardware import collect_cpu_info, collect_memory_info, collect_storage_info
from jarvis_lite.core.health import run_health_check
from jarvis_lite.core.resource_budget import ResourceBudgetManager, take_resource_snapshot
from jarvis_lite.tools.application_registry.models import ApplicationLaunchStatus
from jarvis_lite.tools.apps import ApplicationToolService
from jarvis_lite.tools.audio import AudioToolService
from jarvis_lite.tools.browser import BrowserToolService
from jarvis_lite.tools.browser_control.dom.models import (
    DomExtractionResult,
    VideoResultActionResult,
)
from jarvis_lite.tools.browser_control.errors import BrowserError
from jarvis_lite.tools.browser_control.media.models import (
    MediaActionResult,
    MediaOperationStatus,
    MediaVerificationLevel,
)
from jarvis_lite.tools.browser_control.models import (
    BrowserNavigationResult,
    BrowserNavigationStatus,
)
from jarvis_lite.tools.browser_control.reliability.models import (
    ConnectivityClassification,
    NetworkObservation,
)
from jarvis_lite.tools.browser_control.search.errors import SearchContextError
from jarvis_lite.tools.browser_control.search.models import (
    SearchOutcome,
    SearchRequest,
    SearchResult,
)
from jarvis_lite.tools.browser_control.search.search_service import SearchToolService
from jarvis_lite.tools.browser_control.tabs.models import (
    HistoryNavigationResult,
    TabActionResult,
    TabOperationStatus,
)
from jarvis_lite.tools.contracts import (
    DEFAULT_ACTION_RESULT_SCHEMA,
    ActionOutcome,
    ActionResult,
    ActionResultStatus,
    CapabilityRequirement,
    CleanupState,
    ConfirmationPolicy,
    FieldSchema,
    FieldSchemaProperty,
    ObjectSchema,
    ResourceRequirements,
    TimeoutPolicy,
    ToolCategory,
    ToolDefinition,
    ToolRequest,
    ToolRiskLevel,
    ToolSideEffectType,
    VerificationEvidence,
    VerificationPolicy,
)
from jarvis_lite.tools.display import DisplayToolService
from jarvis_lite.tools.document_control.tool_handlers import (
    handle_documents_clear_context,
    handle_documents_get_metadata,
    handle_documents_inspect_viewers,
    handle_documents_open,
    handle_documents_pdf_extract_text,
    handle_documents_pdf_metadata,
    handle_documents_pdf_page_count,
    handle_documents_pdf_search,
    handle_documents_status,
)
from jarvis_lite.tools.file_control.tool_handlers import (
    handle_files_append_text,
    handle_files_clear_search_context,
    handle_files_create_file,
    handle_files_create_folder,
    handle_files_create_text,
    handle_files_find,
    handle_files_find_latest,
    handle_files_get_metadata,
    handle_files_initialize_text,
    handle_files_inspect_mutation,
    handle_files_last_edit,
    handle_files_last_mutation,
    handle_files_list_directory,
    handle_files_list_roots,
    handle_files_mutation_capabilities,
    handle_files_preview_edit,
    handle_files_read_text,
    handle_files_rename_file,
    handle_files_rename_folder,
    handle_files_replace_content,
    handle_files_replace_text,
    handle_files_search_status,
    handle_text_inspect_target,
    handle_text_type,
)
from jarvis_lite.tools.input_control.factory import create_default_input_executor
from jarvis_lite.tools.input_control.models import (
    CleanupStatus,
    CoordinateSpace,
    InputActionStatus,
    InputVerificationLevel,
    MouseButton,
)
from jarvis_lite.tools.keyboard_tools import KeyboardToolService
from jarvis_lite.tools.media import MediaToolService
from jarvis_lite.tools.mouse_tools import MouseToolService
from jarvis_lite.tools.power import PowerToolService
from jarvis_lite.tools.registry import ToolRegistry
from jarvis_lite.tools.system_control.models import (
    SystemControlStatus,
    SystemVerificationLevel,
)
from jarvis_lite.tools.window_management.models import (
    WindowActionStatus,
    WindowOperation,
)
from jarvis_lite.tools.windows import WindowToolService
from jarvis_lite.tools.workflow_control.tool_handlers import (
    handle_workflows_execute_undo,
    handle_workflows_history,
    handle_workflows_inspect,
    handle_workflows_list,
    handle_workflows_preview,
    handle_workflows_preview_undo,
    handle_workflows_resume,
    handle_workflows_run,
    handle_workflows_status,
)
from jarvis_lite.vision.tool_handlers import (
    handle_vision_activate_target_tool,
    handle_vision_browser_clear_tool,
    handle_vision_browser_inspect_element_tool,
    handle_vision_browser_inspect_page_tool,
    handle_vision_browser_list_headings_tool,
    handle_vision_browser_list_links_tool,
    handle_vision_browser_list_results_tool,
    handle_vision_browser_list_role_tool,
    handle_vision_browser_status_tool,
    handle_vision_clear_context_tool,
    handle_vision_clear_target_context_tool,
    handle_vision_click_target_tool,
    handle_vision_find_target_tool,
    handle_vision_inspect_active_window_tool,
    handle_vision_inspect_control_tool,
    handle_vision_inspect_target_tool,
    handle_vision_list_controls_tool,
    handle_vision_ocr_clear_tool,
    handle_vision_ocr_inspect_active_window_tool,
    handle_vision_ocr_inspect_approved_region_tool,
    handle_vision_ocr_inspect_reference_tool,
    handle_vision_ocr_list_lines_tool,
    handle_vision_ocr_list_words_tool,
    handle_vision_ocr_status_tool,
    handle_vision_preview_action_tool,
    handle_vision_status_tool,
)


class _SnapshotConfigAdapter:
    """Minimal read-only adapter supplying EffectiveConfigSnapshot.config to Phase 2.1/2.2 facades."""

    def __init__(self, snapshot: Any) -> None:
        self._snapshot = snapshot

    def get_config(self) -> Any:
        return self._snapshot.config


def _cfg_mgr_for(context: Any) -> Any:
    mgr = context.services.get("config_manager")
    if mgr is not None:
        return mgr
    if context.config_snapshot is not None:
        return _SnapshotConfigAdapter(context.config_snapshot)
    from jarvis_lite.config.manager import ConfigurationManager

    mgr = ConfigurationManager()
    mgr.load()
    return mgr


def _apps_service(context: Any) -> ApplicationToolService:
    svc = context.services.get("apps")
    if isinstance(svc, ApplicationToolService) or (
        svc is not None and hasattr(svc, "registry") and hasattr(svc, "open")
    ):
        return svc
    cfg = _cfg_mgr_for(context).get_config()
    svc = ApplicationToolService(
        preferred_browser=cfg.applications.preferred_browser,
        cache_enabled=cfg.applications.discovery_cache_enabled,
        cache_ttl_seconds=cfg.applications.discovery_cache_ttl_seconds,
        logger=context.logger,
    )
    context.services["apps"] = svc
    return svc


def _windows_service(context: Any) -> WindowToolService:
    svc = context.services.get("windows")
    if isinstance(svc, WindowToolService):
        return svc
    apps_svc = context.services.get("apps")
    app_reg = apps_svc.registry if isinstance(apps_svc, ApplicationToolService) else None
    cfg = _cfg_mgr_for(context).get_config()
    svc = WindowToolService(
        app_registry=app_reg,
        preferred_browser=cfg.applications.preferred_browser,
        selection_ttl_seconds=float(cfg.window_management.selection_timeout_seconds),
        confirmation_ttl_seconds=float(cfg.window_management.confirmation_timeout_seconds),
        logger=context.logger,
    )
    context.services["windows"] = svc
    return svc


def _input_executor(context: Any):
    ex = context.services.get("input_executor")
    if ex is not None:
        return ex
    apps_svc = context.services.get("apps")
    app_reg = apps_svc.registry if isinstance(apps_svc, ApplicationToolService) else None
    cfg = _cfg_mgr_for(context).get_config()
    ex = create_default_input_executor(config=cfg, app_registry=app_reg, logger=context.logger)
    context.services["input_executor"] = ex
    return ex


def _mouse_service(context: Any) -> MouseToolService:
    svc = context.services.get("mouse")
    if isinstance(svc, MouseToolService):
        return svc
    cfg = _cfg_mgr_for(context).get_config()
    svc = MouseToolService(config=cfg, executor=_input_executor(context), logger=context.logger)
    context.services["mouse"] = svc
    return svc


def _keyboard_service(context: Any) -> KeyboardToolService:
    svc = context.services.get("keyboard")
    if isinstance(svc, KeyboardToolService):
        return svc
    cfg = _cfg_mgr_for(context).get_config()
    svc = KeyboardToolService(config=cfg, executor=_input_executor(context), logger=context.logger)
    context.services["keyboard"] = svc
    return svc


def _audio_service(context: Any) -> AudioToolService:
    svc = context.services.get("audio")
    if isinstance(svc, AudioToolService):
        return svc
    cfg = _cfg_mgr_for(context).get_config()
    svc = AudioToolService(config=cfg, logger=context.logger)
    context.services["audio"] = svc
    return svc


def _display_service(context: Any) -> DisplayToolService:
    svc = context.services.get("display")
    if isinstance(svc, DisplayToolService):
        return svc
    cfg = _cfg_mgr_for(context).get_config()
    svc = DisplayToolService(config=cfg, logger=context.logger)
    context.services["display"] = svc
    return svc


def _media_service(context: Any) -> MediaToolService:
    svc = context.services.get("media")
    if isinstance(svc, MediaToolService):
        return svc
    cfg = _cfg_mgr_for(context).get_config()
    svc = MediaToolService(config=cfg, logger=context.logger)
    context.services["media"] = svc
    return svc


def _power_service(context: Any) -> PowerToolService:
    svc = context.services.get("power")
    if isinstance(svc, PowerToolService):
        return svc
    cfg = _cfg_mgr_for(context).get_config()
    svc = PowerToolService(config=cfg, logger=context.logger)
    context.services["power"] = svc
    return svc


def _browser_service(context: Any) -> BrowserToolService:
    svc = context.services.get("browser")
    if svc is not None and (
        isinstance(svc, BrowserToolService)
        or (hasattr(svc, "list_backends") and hasattr(svc, "close"))
    ):
        return svc
    apps_svc = context.services.get("apps")
    app_reg = apps_svc.registry if isinstance(apps_svc, ApplicationToolService) else None
    cfg_mgr = _cfg_mgr_for(context)
    root = getattr(cfg_mgr, "_project_root", None)
    allow_loopback = bool(context.services.get("allow_test_fixture_loopback", False))
    svc = BrowserToolService(
        project_root=root,
        config_manager=cfg_mgr if hasattr(cfg_mgr, "load") else None,
        app_registry=app_reg,
        logger=context.logger,
        allow_test_fixture_loopback=allow_loopback,
    )
    context.services["browser"] = svc
    return svc


def _search_service(context: Any) -> SearchToolService:
    svc = context.services.get("search")
    if svc is not None and (
        isinstance(svc, SearchToolService)
        or (hasattr(svc, "execute_search") and hasattr(svc, "get_session_state"))
    ):
        return svc
    cfg_mgr = _cfg_mgr_for(context)
    allow_loopback = bool(context.services.get("allow_test_fixture_loopback", False))
    svc = SearchToolService(
        browser_service=_browser_service(context),
        config_manager=cfg_mgr if hasattr(cfg_mgr, "load") else None,
        logger=context.logger,
        allow_test_fixture_loopback=allow_loopback,
    )
    context.services["search"] = svc
    return svc


def _prop(name: str, field_type: str, **kw: Any) -> FieldSchemaProperty:
    return FieldSchemaProperty(name=name, schema=FieldSchema(field_type=field_type, **kw))


def _schema(*props: FieldSchemaProperty, additional: bool = False) -> ObjectSchema:
    return ObjectSchema(properties=props, additional_properties=additional)


# --- Application Adapters ---

def _handle_apps_list(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _apps_service(ctx)
    available_only = bool(req.arguments.get("available_only", False))
    refresh = bool(req.arguments.get("refresh", False))
    category = req.arguments.get("category")
    if available_only:
        items = [
            {
                "app_id": d.app_id,
                "display_name": d.display_name,
                "availability": disc.availability.value,
                "launch_method": disc.launch_method.value if disc.launch_method else None,
            }
            for d, disc in svc.list_available(force_refresh=refresh)
        ]
    else:
        items = [
            {"app_id": d.app_id, "display_name": d.display_name, "category": d.category.value}
            for d in svc.list_supported(category=category)
        ]
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=f"Found {len(items)} application entries.",
        observed_state={"count": len(items), "apps": items},
        verification={"method": "APPLICATION_DISCOVERY", "verified": True},
        evidence=(
            VerificationEvidence(
                verification_method="APPLICATION_DISCOVERY",
                required_postcondition="Enumerate registered applications",
                observed_postcondition=f"Enumerated {len(items)} applications",
                verified=True,
            ),
        ),
    )


def _handle_apps_info(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _apps_service(ctx)
    alias = req.arguments["alias"]
    res = svc.find(alias, force_refresh=bool(req.arguments.get("refresh", False)))
    if not res.found or res.definition is None or res.discovery is None:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.TARGET_NOT_FOUND,
            safe_message=res.message,
            error_code=res.error_code or "TARGET_NOT_FOUND",
            verification={"method": "APPLICATION_DISCOVERY", "verified": False},
        )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=f"{res.definition.display_name}: {res.discovery.availability.value}",
        observed_state={"definition": res.definition.to_dict(), "discovery": res.discovery.to_dict()},
        verification={"method": "APPLICATION_DISCOVERY", "verified": True},
    )


def _handle_apps_status(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _apps_service(ctx)
    st = svc.status(req.arguments["alias"], force_refresh=bool(req.arguments.get("refresh", False)))
    if not st.get("found"):
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.TARGET_NOT_FOUND,
            safe_message=str(st.get("message", "Application not found.")),
            error_code=str(st.get("error_code") or "TARGET_NOT_FOUND"),
            verification={"method": "PROCESS_IDENTITY", "verified": False},
        )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=f"{st['display_name']} is {'running' if st['running'] else 'not running'} ({st['availability']}).",
        observed_state=st,
        verification={"method": "PROCESS_IDENTITY", "verified": True},
    )


def _handle_apps_open(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _apps_service(ctx)
    r = svc.open(
        req.arguments["alias"],
        dry_run=req.dry_run,
        cancellation_token=ctx.cancellation_token,
        config_manager=_cfg_mgr_for(ctx),
        session_id=ctx.session_id,
        input_source=ctx.input_source.value,
    )
    ok_verified = {
        ApplicationLaunchStatus.LAUNCHED_VERIFIED,
        ApplicationLaunchStatus.ALREADY_RUNNING_VERIFIED,
    }
    if r.status == ApplicationLaunchStatus.DRY_RUN_VALID:
        st, out = ActionResultStatus.OK, ActionOutcome.DRY_RUN_COMPLETED
        verified = False
    elif r.status in ok_verified:
        st, out = ActionResultStatus.OK, ActionOutcome.VERIFIED
        verified = True
    elif r.status in {
        ApplicationLaunchStatus.ACTIVATION_REQUESTED,
        ApplicationLaunchStatus.RUNNING_NO_WINDOW_VERIFIED,
        ApplicationLaunchStatus.LAUNCH_UNVERIFIED,
    }:
        st, out = ActionResultStatus.OK, ActionOutcome.UNVERIFIED
        verified = False
    elif r.status == ApplicationLaunchStatus.CANCELLED:
        st, out = ActionResultStatus.CANCELLED, ActionOutcome.CANCELLED
        verified = False
    elif r.status == ApplicationLaunchStatus.UNSAFE_TARGET:
        st, out = ActionResultStatus.FAILED, ActionOutcome.INVALID_ARGUMENT
        verified = False
    elif r.status in {
        ApplicationLaunchStatus.NOT_INSTALLED,
        ApplicationLaunchStatus.UNSUPPORTED_PLATFORM,
    }:
        st, out = ActionResultStatus.FAILED, ActionOutcome.UNSUPPORTED
        verified = False
    elif r.status == ApplicationLaunchStatus.DISABLED:
        st, out = ActionResultStatus.FAILED, ActionOutcome.FEATURE_DISABLED
        verified = False
    elif r.status == ApplicationLaunchStatus.TIMEOUT:
        st, out = ActionResultStatus.FAILED, ActionOutcome.TIMEOUT
        verified = False
    else:
        st, out = ActionResultStatus.FAILED, ActionOutcome.FAILED
        verified = False

    obs = r.to_dict()
    obs["application_status"] = r.status.value
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=st,
        outcome=out,
        safe_message=r.message,
        observed_state=obs,
        verification={"method": "PROCESS_IDENTITY", "verified": verified},
        evidence=(
            VerificationEvidence(
                verification_method="PROCESS_IDENTITY",
                required_postcondition="Verified process or window observed",
                observed_postcondition=r.status.value,
                verified=verified,
            ),
        ),
        error_code=r.error_code,
        warnings=list(r.warnings),
        side_effect_possible=(not req.dry_run and r.status not in {ApplicationLaunchStatus.DISABLED, ApplicationLaunchStatus.INVALID_APPLICATION, ApplicationLaunchStatus.UNSAFE_TARGET}),
    )


# --- Window Adapters ---

def _translate_window_result(req: ToolRequest, r: Any, method: str) -> ActionResult:
    wmap = {
        WindowActionStatus.SUCCESS_VERIFIED: (ActionResultStatus.OK, ActionOutcome.VERIFIED, True),
        WindowActionStatus.ALREADY_IN_REQUESTED_STATE: (ActionResultStatus.OK, ActionOutcome.ALREADY_IN_REQUESTED_STATE, True),
        WindowActionStatus.DRY_RUN_COMPLETED: (ActionResultStatus.OK, ActionOutcome.DRY_RUN_COMPLETED, False),
        WindowActionStatus.ACTION_REQUESTED_UNVERIFIED: (ActionResultStatus.OK, ActionOutcome.UNVERIFIED, False),
        WindowActionStatus.REQUIRES_CONFIRMATION: (ActionResultStatus.NEEDS_CONFIRMATION, ActionOutcome.FAILED, False),
        WindowActionStatus.CANCELLED: (ActionResultStatus.CANCELLED, ActionOutcome.CANCELLED, False),
        WindowActionStatus.TIMEOUT: (ActionResultStatus.FAILED, ActionOutcome.TIMEOUT, False),
        WindowActionStatus.TARGET_NOT_FOUND: (ActionResultStatus.FAILED, ActionOutcome.TARGET_NOT_FOUND, False),
        WindowActionStatus.TARGET_AMBIGUOUS: (ActionResultStatus.FAILED, ActionOutcome.TARGET_AMBIGUOUS, False),
        WindowActionStatus.TARGET_STALE: (ActionResultStatus.FAILED, ActionOutcome.TARGET_CHANGED, False),
        WindowActionStatus.TARGET_RESTRICTED: (ActionResultStatus.FAILED, ActionOutcome.PERMISSION_DENIED, False),
        WindowActionStatus.INVALID_ARGUMENT: (ActionResultStatus.FAILED, ActionOutcome.INVALID_ARGUMENT, False),
        WindowActionStatus.PERMISSION_DENIED: (ActionResultStatus.FAILED, ActionOutcome.PERMISSION_DENIED, False),
        WindowActionStatus.UNSUPPORTED_OPERATION: (ActionResultStatus.FAILED, ActionOutcome.UNSUPPORTED, False),
    }
    st, out, verified = wmap.get(r.status, (ActionResultStatus.FAILED, ActionOutcome.FAILED, False))
    obs = r.to_dict()
    obs["application_status"] = r.status.value
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=st,
        outcome=out,
        safe_message=r.message,
        observed_state=obs,
        verification={"method": method, "verified": verified},
        evidence=(
            VerificationEvidence(
                verification_method=method,
                required_postcondition=f"Confirm {r.operation.value}",
                observed_postcondition=r.status.value,
                verified=verified,
            ),
        ),
        error_code=r.error_code,
        warnings=list(r.warnings),
        side_effect_possible=(not req.dry_run and st == ActionResultStatus.OK),
        confirmation_reference=r.confirmation_id,
    )


def _handle_windows_list(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _windows_service(ctx)
    wins = svc.list(
        app=req.arguments.get("app"),
        only_minimized=bool(req.arguments.get("only_minimized", False)),
        only_maximized=bool(req.arguments.get("only_maximized", False)),
    )
    items = [w.to_dict() for w in wins]
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=f"Observed {len(items)} manageable windows.",
        observed_state={"count": len(items), "windows": items},
        verification={"method": "WINDOW_STATE", "verified": True},
    )


def _handle_windows_active(req: ToolRequest, ctx: Any) -> ActionResult:
    w = _windows_service(ctx).active()
    if w is None:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.TARGET_NOT_FOUND,
            safe_message="No manageable foreground window detected.",
            error_code="TARGET_NOT_FOUND",
            verification={"method": "FOREGROUND_WINDOW", "verified": False},
        )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=f"Active window: {w.app_display_name} ({w.window_id}).",
        observed_state={"window": w.to_dict()},
        verification={"method": "FOREGROUND_WINDOW", "verified": True},
    )


def _handle_windows_inspect(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _windows_service(ctx)
    res = svc._resolver.resolve(req.arguments["target"], operation=WindowOperation.FOCUS)
    if not res.resolved or res.window is None:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.TARGET_AMBIGUOUS if res.error_code == "TARGET_AMBIGUOUS" else ActionOutcome.TARGET_NOT_FOUND,
            safe_message=res.message,
            error_code=res.error_code or "TARGET_NOT_FOUND",
            verification={"method": "WINDOW_STATE", "verified": False},
        )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=f"Inspected {res.window.app_display_name} ({res.window.window_id}).",
        observed_state={"window": res.window.to_dict()},
        verification={"method": "WINDOW_STATE", "verified": True},
    )


def _win_action_handler(method_name: str, verify_method: str, *arg_keys: str):
    def _fn(req: ToolRequest, ctx: Any) -> ActionResult:
        svc = _windows_service(ctx)
        kw = {
            "dry_run": req.dry_run,
            "cancellation_token": ctx.cancellation_token,
            "config_manager": _cfg_mgr_for(ctx),
            "session_id": ctx.session_id,
            "input_source": ctx.input_source.value,
        }
        if method_name == "close" and req.confirmation_reference:
            kw["confirmation"] = req.confirmation_reference
        pos = [req.arguments["window_id"]] + [req.arguments[k] for k in arg_keys]
        r = getattr(svc, method_name)(*pos, **kw)
        return _translate_window_result(req, r, verify_method)

    return _fn


# --- Input (Mouse & Keyboard) Adapters ---

def _translate_input_result(req: ToolRequest, r: Any, verify_method: str) -> ActionResult:
    imap = {
        InputActionStatus.SUCCESS_VERIFIED: (ActionResultStatus.OK, ActionOutcome.VERIFIED),
        InputActionStatus.INPUT_SUBMITTED: (ActionResultStatus.OK, ActionOutcome.INPUT_SUBMITTED),
        InputActionStatus.DRY_RUN_COMPLETED: (ActionResultStatus.OK, ActionOutcome.DRY_RUN_COMPLETED),
        InputActionStatus.PARTIAL_EXECUTION: (ActionResultStatus.FAILED, ActionOutcome.PARTIALLY_EXECUTED),
        InputActionStatus.CANCELLED: (ActionResultStatus.CANCELLED, ActionOutcome.CANCELLED),
        InputActionStatus.EMERGENCY_STOPPED: (ActionResultStatus.CANCELLED, ActionOutcome.CANCELLED),
        InputActionStatus.TIMEOUT: (ActionResultStatus.FAILED, ActionOutcome.TIMEOUT),
        InputActionStatus.TARGET_NOT_FOUND: (ActionResultStatus.FAILED, ActionOutcome.TARGET_NOT_FOUND),
        InputActionStatus.TARGET_AMBIGUOUS: (ActionResultStatus.FAILED, ActionOutcome.TARGET_AMBIGUOUS),
        InputActionStatus.TARGET_CHANGED: (ActionResultStatus.FAILED, ActionOutcome.TARGET_CHANGED),
        InputActionStatus.TARGET_RESTRICTED: (ActionResultStatus.FAILED, ActionOutcome.PERMISSION_DENIED),
        InputActionStatus.INVALID_ARGUMENT: (ActionResultStatus.FAILED, ActionOutcome.INVALID_ARGUMENT),
        InputActionStatus.DISABLED: (ActionResultStatus.FAILED, ActionOutcome.FEATURE_DISABLED),
        InputActionStatus.CLEANUP_FAILED: (ActionResultStatus.FAILED, ActionOutcome.CLEANUP_FAILED),
    }
    st, out = imap.get(r.status, (ActionResultStatus.FAILED, ActionOutcome.FAILED))
    verified = r.verification_level == InputVerificationLevel.CURSOR_POSITION_VERIFIED
    cmap = {
        CleanupStatus.NOT_NEEDED: CleanupState.NOT_NEEDED,
        CleanupStatus.COMPLETE: CleanupState.COMPLETE,
        CleanupStatus.CLEANUP_FAILED: CleanupState.CLEANUP_FAILED,
    }
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=st,
        outcome=out,
        safe_message=r.safe_message,
        observed_state=r.to_dict(),
        verification={"method": verify_method, "verified": verified, "level": r.verification_level.value},
        evidence=(
            VerificationEvidence(
                verification_method=verify_method,
                required_postcondition="Input event accepted / cursor verified",
                observed_postcondition=r.verification_level.value,
                verified=verified,
            ),
        ),
        error_code=r.error_code,
        warnings=list(r.warnings),
        side_effect_possible=r.side_effect_possible,
        cleanup_status=cmap.get(r.cleanup_status, CleanupState.NOT_NEEDED),
    )


def _handle_mouse_position(req: ToolRequest, ctx: Any) -> ActionResult:
    r = _mouse_service(ctx).position(
        session_id=ctx.session_id,
        input_source=ctx.input_source.value,
        cancellation_token=ctx.cancellation_token,
    )
    return _translate_input_result(req, r, "CURSOR_POSITION")


def _handle_mouse_move(req: ToolRequest, ctx: Any) -> ActionResult:
    cs = CoordinateSpace(req.arguments.get("coordinate_space", CoordinateSpace.DESKTOP_ABSOLUTE.value))
    r = _mouse_service(ctx).move(
        req.arguments["x"],
        req.arguments["y"],
        target=req.arguments.get("target"),
        coordinate_space=cs,
        duration_seconds=req.arguments.get("duration_seconds"),
        dry_run=req.dry_run,
        session_id=ctx.session_id,
        input_source=ctx.input_source.value,
        cancellation_token=ctx.cancellation_token,
    )
    return _translate_input_result(req, r, "CURSOR_POSITION")


def _handle_mouse_move_relative(req: ToolRequest, ctx: Any) -> ActionResult:
    r = _mouse_service(ctx).move_relative(
        req.arguments["dx"],
        req.arguments["dy"],
        duration_seconds=req.arguments.get("duration_seconds"),
        dry_run=req.dry_run,
        session_id=ctx.session_id,
        input_source=ctx.input_source.value,
        cancellation_token=ctx.cancellation_token,
    )
    return _translate_input_result(req, r, "CURSOR_POSITION")


def _handle_mouse_click(req: ToolRequest, ctx: Any) -> ActionResult:
    r = _mouse_service(ctx).click(
        button=MouseButton(str(req.arguments.get("button", "LEFT")).upper()),
        x=req.arguments.get("x"),
        y=req.arguments.get("y"),
        target=req.arguments.get("target"),
        count=int(req.arguments.get("count", 1)),
        dry_run=req.dry_run,
        session_id=ctx.session_id,
        input_source=ctx.input_source.value,
        cancellation_token=ctx.cancellation_token,
    )
    return _translate_input_result(req, r, "INPUT_EVENT_SUBMISSION")


def _handle_mouse_double_click(req: ToolRequest, ctx: Any) -> ActionResult:
    r = _mouse_service(ctx).double_click(
        x=req.arguments.get("x"),
        y=req.arguments.get("y"),
        target=req.arguments.get("target"),
        dry_run=req.dry_run,
        session_id=ctx.session_id,
        input_source=ctx.input_source.value,
        cancellation_token=ctx.cancellation_token,
    )
    return _translate_input_result(req, r, "INPUT_EVENT_SUBMISSION")


def _handle_mouse_scroll(req: ToolRequest, ctx: Any) -> ActionResult:
    r = _mouse_service(ctx).scroll(
        direction=str(req.arguments.get("direction", "down")).lower(),
        steps=int(req.arguments.get("steps", 3)),
        target=req.arguments.get("target"),
        dry_run=req.dry_run,
        session_id=ctx.session_id,
        input_source=ctx.input_source.value,
        cancellation_token=ctx.cancellation_token,
    )
    return _translate_input_result(req, r, "INPUT_EVENT_SUBMISSION")


def _handle_mouse_drag(req: ToolRequest, ctx: Any) -> ActionResult:
    r = _mouse_service(ctx).drag(
        req.arguments["start_x"],
        req.arguments["start_y"],
        req.arguments["end_x"],
        req.arguments["end_y"],
        duration_seconds=float(req.arguments.get("duration_seconds", 0.3)),
        dry_run=req.dry_run,
        session_id=ctx.session_id,
        input_source=ctx.input_source.value,
        cancellation_token=ctx.cancellation_token,
    )
    return _translate_input_result(req, r, "CURSOR_POSITION")


def _handle_keyboard_press(req: ToolRequest, ctx: Any) -> ActionResult:
    r = _keyboard_service(ctx).press(
        req.arguments["key"],
        target=req.arguments["target"],
        count=int(req.arguments.get("count", 1)),
        dry_run=req.dry_run,
        session_id=ctx.session_id,
        input_source=ctx.input_source.value,
        cancellation_token=ctx.cancellation_token,
    )
    return _translate_input_result(req, r, "INPUT_EVENT_SUBMISSION")


def _handle_keyboard_shortcut(req: ToolRequest, ctx: Any) -> ActionResult:
    r = _keyboard_service(ctx).shortcut(
        req.arguments["shortcut"],
        target=req.arguments["target"],
        dry_run=req.dry_run,
        session_id=ctx.session_id,
        input_source=ctx.input_source.value,
        cancellation_token=ctx.cancellation_token,
    )
    return _translate_input_result(req, r, "INPUT_EVENT_SUBMISSION")


def _handle_keyboard_type_text(req: ToolRequest, ctx: Any) -> ActionResult:
    r = _keyboard_service(ctx).type_text(
        req.arguments["text"],
        target=req.arguments["target"],
        dry_run=req.dry_run,
        session_id=ctx.session_id,
        input_source=ctx.input_source.value,
        cancellation_token=ctx.cancellation_token,
    )
    return _translate_input_result(req, r, "INPUT_EVENT_SUBMISSION")


def _handle_automation_stop(req: ToolRequest, ctx: Any) -> ActionResult:
    ctx.cancellation_token.set()
    r = _mouse_service(ctx).stop()
    return _translate_input_result(req, r, "EMERGENCY_STOP")


# --- System Control Adapters ---

def _translate_system_result(req: ToolRequest, r: Any, method: str) -> ActionResult:
    smap = {
        SystemControlStatus.SUCCESS_VERIFIED: (ActionResultStatus.OK, ActionOutcome.VERIFIED),
        SystemControlStatus.ALREADY_IN_REQUESTED_STATE: (ActionResultStatus.OK, ActionOutcome.ALREADY_IN_REQUESTED_STATE),
        SystemControlStatus.ADJUSTED_VALUE_VERIFIED: (ActionResultStatus.OK, ActionOutcome.ADJUSTED_VALUE_VERIFIED),
        SystemControlStatus.DRY_RUN_COMPLETED: (ActionResultStatus.OK, ActionOutcome.DRY_RUN_COMPLETED),
        SystemControlStatus.ACTION_REQUESTED_UNVERIFIED: (ActionResultStatus.OK, ActionOutcome.UNVERIFIED),
        SystemControlStatus.REQUIRES_CONFIRMATION: (ActionResultStatus.NEEDS_CONFIRMATION, ActionOutcome.FAILED),
        SystemControlStatus.CANCELLED: (ActionResultStatus.CANCELLED, ActionOutcome.CANCELLED),
        SystemControlStatus.FEATURE_DISABLED: (ActionResultStatus.FAILED, ActionOutcome.FEATURE_DISABLED),
        SystemControlStatus.DEVICE_NOT_FOUND: (ActionResultStatus.FAILED, ActionOutcome.TARGET_NOT_FOUND),
        SystemControlStatus.DEVICE_UNAVAILABLE: (ActionResultStatus.FAILED, ActionOutcome.UNSUPPORTED),
        SystemControlStatus.TARGET_CHANGED: (ActionResultStatus.FAILED, ActionOutcome.TARGET_CHANGED),
        SystemControlStatus.INVALID_ARGUMENT: (ActionResultStatus.FAILED, ActionOutcome.INVALID_ARGUMENT),
        SystemControlStatus.PERMISSION_DENIED: (ActionResultStatus.FAILED, ActionOutcome.PERMISSION_DENIED),
        SystemControlStatus.CONFIRMATION_EXPIRED: (ActionResultStatus.FAILED, ActionOutcome.PERMISSION_DENIED),
        SystemControlStatus.UNSUPPORTED_OPERATION: (ActionResultStatus.FAILED, ActionOutcome.UNSUPPORTED),
        SystemControlStatus.TIMEOUT: (ActionResultStatus.FAILED, ActionOutcome.TIMEOUT),
    }
    st, out = smap.get(r.status, (ActionResultStatus.FAILED, ActionOutcome.FAILED))
    verified = r.verification_level in {
        SystemVerificationLevel.STATE_READBACK_VERIFIED,
        SystemVerificationLevel.ADJUSTED_STATE_VERIFIED,
    }
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=st,
        outcome=out,
        safe_message=r.safe_message,
        observed_state=r.to_dict(),
        verification={"method": method, "verified": verified, "level": r.verification_level.value},
        evidence=(
            VerificationEvidence(
                verification_method=method,
                required_postcondition="State read-back matches requested bounds",
                observed_postcondition=r.verification_level.value,
                verified=verified,
            ),
        ),
        error_code=r.error_code,
        warnings=list(r.warnings),
        side_effect_possible=r.side_effect_possible,
        confirmation_reference=r.confirmation_reference,
    )


def _sys_audio(op: str, method: str = "AUDIO_ENDPOINT_READBACK"):
    def _fn(req: ToolRequest, ctx: Any) -> ActionResult:
        svc = _audio_service(ctx)
        if op == "get_volume":
            r = svc.get_volume(session_id=ctx.session_id, input_source=ctx.input_source.value, cancellation_token=ctx.cancellation_token)
        elif op == "set_volume":
            r = svc.set_volume(
                req.arguments["percent"],
                dry_run=req.dry_run,
                confirmation_reference=req.confirmation_reference,
                session_id=ctx.session_id,
                input_source=ctx.input_source.value,
                cancellation_token=ctx.cancellation_token,
            )
        elif op == "increase_volume":
            r = svc.increase_volume(
                req.arguments.get("step"),
                dry_run=req.dry_run,
                confirmation_reference=req.confirmation_reference,
                session_id=ctx.session_id,
                input_source=ctx.input_source.value,
                cancellation_token=ctx.cancellation_token,
            )
        elif op == "decrease_volume":
            r = svc.decrease_volume(
                req.arguments.get("step"),
                dry_run=req.dry_run,
                session_id=ctx.session_id,
                input_source=ctx.input_source.value,
                cancellation_token=ctx.cancellation_token,
            )
        elif op == "get_mute":
            r = svc.get_mute_state(session_id=ctx.session_id, input_source=ctx.input_source.value, cancellation_token=ctx.cancellation_token)
        elif op == "mute":
            r = svc.mute(dry_run=req.dry_run, session_id=ctx.session_id, input_source=ctx.input_source.value, cancellation_token=ctx.cancellation_token)
        elif op == "unmute":
            r = svc.unmute(dry_run=req.dry_run, confirmation_reference=req.confirmation_reference, session_id=ctx.session_id, input_source=ctx.input_source.value, cancellation_token=ctx.cancellation_token)
        else:
            r = svc.list_devices(session_id=ctx.session_id, input_source=ctx.input_source.value, cancellation_token=ctx.cancellation_token)
        return _translate_system_result(req, r, method)

    return _fn


def _sys_display(op: str):
    def _fn(req: ToolRequest, ctx: Any) -> ActionResult:
        svc = _display_service(ctx)
        if op == "list":
            r = svc.list_displays(session_id=ctx.session_id, cancellation_token=ctx.cancellation_token)
        elif op == "get":
            r = svc.get_brightness(target_display=req.arguments.get("target_display"), session_id=ctx.session_id, cancellation_token=ctx.cancellation_token)
        elif op == "set":
            r = svc.set_brightness(req.arguments["percent"], target_display=req.arguments.get("target_display"), dry_run=req.dry_run, session_id=ctx.session_id, cancellation_token=ctx.cancellation_token)
        elif op == "inc":
            r = svc.increase_brightness(req.arguments.get("step"), target_display=req.arguments.get("target_display"), dry_run=req.dry_run, session_id=ctx.session_id, cancellation_token=ctx.cancellation_token)
        else:
            r = svc.decrease_brightness(req.arguments.get("step"), target_display=req.arguments.get("target_display"), dry_run=req.dry_run, session_id=ctx.session_id, cancellation_token=ctx.cancellation_token)
        return _translate_system_result(req, r, "DISPLAY_BRIGHTNESS_READBACK")

    return _fn


def _sys_media(op: str):
    def _fn(req: ToolRequest, ctx: Any) -> ActionResult:
        svc = _media_service(ctx)
        if op == "status":
            r = svc.status(session_id=ctx.session_id)
        else:
            r = getattr(svc, op)(target=req.arguments.get("target"), dry_run=req.dry_run, session_id=ctx.session_id)
        return _translate_system_result(req, r, "MEDIA_SESSION_STATE")

    return _fn


def _sys_power(op: str):
    def _fn(req: ToolRequest, ctx: Any) -> ActionResult:
        svc = _power_service(ctx)
        if op == "battery":
            r = svc.battery_status(session_id=ctx.session_id)
            return _translate_system_result(req, r, "BATTERY_OBSERVATION")
        if op == "power_status":
            r = svc.power_status(session_id=ctx.session_id)
            return _translate_system_result(req, r, "POWER_OBSERVATION")
        kw: dict[str, Any] = {
            "dry_run": req.dry_run,
            "confirmation_reference": req.confirmation_reference,
            "session_id": ctx.session_id,
            "input_source": ctx.input_source.value,
        }
        if op in {"shutdown", "restart"}:
            kw["force"] = False
        r = getattr(svc, op)(**kw)
        return _translate_system_result(req, r, "POWER_POLICY")

    return _fn


# --- Foundation Diagnostics & System Info Adapters ---

def _handle_foundation_system(kind: str):
    def _fn(req: ToolRequest, ctx: Any) -> ActionResult:
        cfg = _cfg_mgr_for(ctx).get_config()
        if kind == "memory":
            mem = collect_memory_info()
            obs = mem.to_dict()
            msg = f"RAM Available: {mem.available_mib} / {mem.total_mib} MiB ({mem.used_percent}% used)."
        elif kind == "cpu":
            cpu = collect_cpu_info(sample_interval_sec=0.05)
            obs = cpu.to_dict()
            msg = f"CPU: {cpu.model_name or 'unknown'} | Util={cpu.current_util_percent}% | Cores={cpu.physical_cores}C/{cpu.logical_processors}T."
        elif kind == "storage":
            st = collect_storage_info()
            obs = st.to_dict()
            msg = f"Free Disk ({st.project_drive}): {st.project_free_gib} GiB."
        elif kind == "resources":
            snap = take_resource_snapshot()
            adm = ResourceBudgetManager(cfg.performance).evaluate_operation(
                "command_processing",
                estimated_ram_mb=None,
                snapshot=snap,
            )
            obs = {"snapshot": snap.to_dict(), "admission": adm.to_dict()}
            msg = f"Process RSS={snap.process_rss_mb} MiB, Admission={adm.decision}."
        else:
            health = run_health_check(config_manager=_cfg_mgr_for(ctx))
            obs = health.to_dict()
            msg = f"Doctor overall status={health.overall_status}, foundation_ready={health.foundation_ready}."

        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=msg,
            observed_state=obs,
            verification={"method": "SYSTEM_OBSERVATION", "verified": True},
        )

    return _fn


# --- Browser Automation Adapters (Phase 03, Part 3.1) ---

def _browser_nav_to_action_result(
    req: ToolRequest,
    nav: BrowserNavigationResult,
    method: str = "BROWSER_URL_OBSERVATION",
) -> ActionResult:
    obs = nav.to_dict()
    if nav.status == BrowserNavigationStatus.DRY_RUN:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message=nav.message,
            observed_state=obs,
            warnings=list(nav.warnings),
            verification={"method": method, "verified": False},
        )
    if nav.status == BrowserNavigationStatus.NAVIGATION_REQUESTED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.INPUT_SUBMITTED,
            safe_message=nav.message,
            observed_state=obs,
            warnings=list(nav.warnings),
            side_effect_possible=True,
            verification={"method": "WEBBROWSER_DISPATCH", "verified": False},
        )
    if nav.status == BrowserNavigationStatus.SUCCESS:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=nav.message,
            observed_state=obs,
            warnings=list(nav.warnings),
            side_effect_possible=True,
            verification={"method": method, "verified": True},
        )
    if nav.status == BrowserNavigationStatus.CANCELLED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.CANCELLED,
            outcome=ActionOutcome.CANCELLED,
            safe_message=nav.message,
            observed_state=obs,
            warnings=list(nav.warnings),
            error_code=nav.error_code or "BROWSER_CANCELLED",
            verification={"method": method, "verified": False},
        )
    if nav.status == BrowserNavigationStatus.TIMEOUT:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.TIMEOUT,
            safe_message=nav.message,
            observed_state=obs,
            warnings=list(nav.warnings),
            error_code=nav.error_code or "BROWSER_NAVIGATION_TIMEOUT",
            side_effect_possible=True,
            verification={"method": method, "verified": False},
        )
    if nav.status == BrowserNavigationStatus.HTTP_ERROR:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.FAILED,
            safe_message=nav.message,
            observed_state=obs,
            warnings=list(nav.warnings),
            error_code=nav.error_code or "BROWSER_HTTP_ERROR",
            side_effect_possible=True,
            verification={"method": method, "verified": True},
        )

    code = nav.error_code or "BROWSER_NAVIGATION_FAILED"
    if code == "BROWSER_FEATURE_DISABLED":
        outcome = ActionOutcome.FEATURE_DISABLED
    elif code in {"BROWSER_BLOCKED_SCHEME", "BROWSER_BLOCKED_TARGET", "BROWSER_REDIRECT_BLOCKED", "BROWSER_INTERNET_DISABLED"}:
        outcome = ActionOutcome.PERMISSION_DENIED
    elif code == "BROWSER_INVALID_URL":
        outcome = ActionOutcome.INVALID_ARGUMENT
    elif code in {"BROWSER_NOT_FOUND", "BROWSER_SESSION_NOT_ACTIVE", "BROWSER_SESSION_DISCONNECTED", "BROWSER_PAGE_CLOSED"}:
        outcome = ActionOutcome.TARGET_NOT_FOUND
    else:
        outcome = ActionOutcome.FAILED
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.FAILED,
        outcome=outcome,
        safe_message=nav.message,
        observed_state=obs,
        warnings=list(nav.warnings),
        error_code=code,
        verification={"method": method, "verified": False},
    )


def _handle_browser_list_backends(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _browser_service(ctx)
    backends = svc.list_backends()
    pw_ok, pw_reason = svc.is_playwright_ready()
    items = [b.to_dict() for b in backends]
    avail_names = [b.display_name for b in backends if b.available]
    msg = (
        f"Playwright ready={pw_ok}. Installed supported browsers: {', '.join(avail_names) or 'none'}."
        if not pw_reason
        else f"Playwright unavailable ({pw_reason}). Installed browsers: {', '.join(avail_names) or 'none'}."
    )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=msg,
        observed_state={"playwright_ready": pw_ok, "backends": items},
        verification={"method": "BROWSER_DISCOVERY", "verified": True},
    )


def _handle_browser_status(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _browser_service(ctx)
    snap = svc.status()
    pw_ok, _ = svc.is_playwright_ready()
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=(
            f"Browser session {snap.session_id or 'none'} status={snap.status.value}"
            + (f", url={snap.current_url}" if snap.current_url else "")
        ),
        observed_state={"playwright_ready": pw_ok, "session": snap.to_dict()},
        verification={"method": "BROWSER_STATE_OBSERVATION", "verified": True},
    )


def _handle_browser_launch(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _browser_service(ctx)
    res = svc.launch(
        browser=req.arguments.get("browser"),
        profile_mode=req.arguments.get("profile_mode"),
        headless=req.arguments.get("headless"),
        dry_run=req.dry_run,
        cancellation_token=ctx.cancellation_token,
    )
    obs = res.to_dict()
    if res.status == BrowserNavigationStatus.DRY_RUN:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            verification={"method": "BROWSER_SESSION_ACTIVE", "verified": False},
        )
    if res.status == BrowserNavigationStatus.SUCCESS:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.ALREADY_IN_REQUESTED_STATE if res.reused_existing else ActionOutcome.VERIFIED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            side_effect_possible=True,
            verification={"method": "BROWSER_SESSION_ACTIVE", "verified": True},
        )
    if res.status == BrowserNavigationStatus.CANCELLED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.CANCELLED,
            outcome=ActionOutcome.CANCELLED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            error_code=res.error_code or "BROWSER_CANCELLED",
            verification={"method": "BROWSER_SESSION_ACTIVE", "verified": False},
        )
    code = res.error_code or "BROWSER_LAUNCH_FAILED"
    outcome = (
        ActionOutcome.FEATURE_DISABLED
        if code == "BROWSER_FEATURE_DISABLED"
        else (
            ActionOutcome.TARGET_NOT_FOUND
            if code == "BROWSER_NOT_FOUND"
            else (ActionOutcome.TIMEOUT if code == "BROWSER_LAUNCH_TIMEOUT" else ActionOutcome.FAILED)
        )
    )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.FAILED,
        outcome=outcome,
        safe_message=res.message,
        observed_state=obs,
        warnings=list(res.warnings),
        error_code=code,
        verification={"method": "BROWSER_SESSION_ACTIVE", "verified": False},
    )


def _handle_browser_open_url(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _browser_service(ctx)
    res = svc.open_url(
        req.arguments["target"],
        mode=str(req.arguments.get("mode", "managed")),
        browser=req.arguments.get("browser"),
        headless=req.arguments.get("headless"),
        dry_run=req.dry_run,
        cancellation_token=ctx.cancellation_token,
    )
    return _browser_nav_to_action_result(req, res)


def _handle_browser_navigate(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _browser_service(ctx)
    res = svc.navigate(
        req.arguments["url"],
        auto_launch=bool(req.arguments.get("auto_launch", True)),
        browser=req.arguments.get("browser"),
        headless=req.arguments.get("headless"),
        dry_run=req.dry_run,
        cancellation_token=ctx.cancellation_token,
    )
    return _browser_nav_to_action_result(req, res)


def _handle_browser_open_external(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _browser_service(ctx)
    res = svc.open_external_url(
        req.arguments["url"],
        dry_run=req.dry_run,
        cancellation_token=ctx.cancellation_token,
    )
    return _browser_nav_to_action_result(req, res, method="WEBBROWSER_DISPATCH")


def _handle_browser_current_url(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _browser_service(ctx)
    try:
        url = svc.get_current_url()
    except BrowserError as exc:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.TARGET_NOT_FOUND,
            safe_message=str(exc),
            error_code=exc.error_code,
            verification={"method": "BROWSER_URL_OBSERVATION", "verified": False},
        )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=f"Current managed browser URL: {url}",
        observed_state={"url": url},
        verification={"method": "BROWSER_URL_OBSERVATION", "verified": True},
    )


def _handle_browser_page_info(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _browser_service(ctx)
    try:
        info = svc.get_page_info()
    except BrowserError as exc:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.TARGET_NOT_FOUND,
            safe_message=str(exc),
            error_code=exc.error_code,
            verification={"method": "BROWSER_URL_OBSERVATION", "verified": False},
        )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=f"Page '{info.title or 'untitled'}' at {info.url}",
        observed_state=info.to_dict(),
        verification={"method": "BROWSER_URL_OBSERVATION", "verified": True},
    )


def _handle_browser_close(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _browser_service(ctx)
    res = svc.close(dry_run=req.dry_run)
    obs = res.to_dict()
    if res.status == BrowserNavigationStatus.DRY_RUN:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message=res.message,
            observed_state=obs,
            verification={"method": "BROWSER_SESSION_CLOSED", "verified": False},
        )
    if res.status == BrowserNavigationStatus.SUCCESS:
        cstate = (
            CleanupState.NOT_NEEDED
            if res.cleanup_state == "NOT_NEEDED"
            else CleanupState.COMPLETE
        )
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=(
                ActionOutcome.ALREADY_IN_REQUESTED_STATE
                if res.closed_session_id is None
                else ActionOutcome.VERIFIED
            ),
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            cleanup_status=cstate,
            verification={"method": "BROWSER_SESSION_CLOSED", "verified": True},
        )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.FAILED,
        outcome=ActionOutcome.CLEANUP_FAILED,
        safe_message=res.message,
        observed_state=obs,
        warnings=list(res.warnings),
        error_code=res.error_code or "BROWSER_CLEANUP_FAILED",
        cleanup_status=CleanupState.CLEANUP_FAILED,
        verification={"method": "BROWSER_SESSION_CLOSED", "verified": False},
    )


# --- Browser Search Adapters (Phase 03, Part 3.2) ---

def _search_result_to_action_result(
    req: ToolRequest,
    res: SearchResult,
    *,
    include_sensitive_urls: bool = False,
) -> ActionResult:
    obs = res.to_safe_observed_state(include_sensitive_urls=include_sensitive_urls)
    if res.outcome == SearchOutcome.DRY_RUN_COMPLETED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            duration_ms=res.duration_ms,
            verification={
                "method": "search_destination_and_query_readback",
                "verified": False,
                "scope": "dry_run_preview",
            },
        )
    if res.outcome == SearchOutcome.SEARCH_NAVIGATION_VERIFIED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            duration_ms=res.duration_ms,
            side_effect_possible=True,
            verification={
                "method": "search_destination_and_query_readback",
                "verified": True,
                "scope": "search_navigation_only",
            },
        )
    if res.outcome == SearchOutcome.SEARCH_NAVIGATION_REQUESTED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.INPUT_SUBMITTED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            duration_ms=res.duration_ms,
            side_effect_possible=True,
            verification={
                "method": "webbrowser_dispatch",
                "verified": False,
                "scope": "external_browser_request_only",
            },
        )
    if res.outcome == SearchOutcome.CANCELLED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.CANCELLED,
            outcome=ActionOutcome.CANCELLED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            error_code=res.error_code or "CANCELLED",
            duration_ms=res.duration_ms,
            verification={"method": "search_destination_and_query_readback", "verified": False},
        )

    if res.outcome == SearchOutcome.SEARCH_TIMEOUT:
        out_canon = ActionOutcome.TIMEOUT
    elif res.error_code == "BROWSER_FEATURE_DISABLED":
        out_canon = ActionOutcome.FEATURE_DISABLED
    elif res.outcome == SearchOutcome.PERMISSION_DENIED:
        out_canon = ActionOutcome.PERMISSION_DENIED
    elif res.outcome in {SearchOutcome.SEARCH_QUERY_INVALID, SearchOutcome.SEARCH_QUERY_MISSING}:
        out_canon = ActionOutcome.INVALID_ARGUMENT
    elif res.outcome in {
        SearchOutcome.SEARCH_QUERY_MISMATCH,
        SearchOutcome.SEARCH_DESTINATION_MISMATCH,
        SearchOutcome.USER_ATTENTION_REQUIRED,
    }:
        out_canon = ActionOutcome.UNVERIFIED
    elif res.outcome in {
        SearchOutcome.BROWSER_UNAVAILABLE,
        SearchOutcome.SESSION_DISCONNECTED,
        SearchOutcome.PAGE_CLOSED,
        SearchOutcome.SEARCH_PROVIDER_UNAVAILABLE,
    }:
        out_canon = ActionOutcome.TARGET_NOT_FOUND
    else:
        out_canon = ActionOutcome.FAILED

    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.FAILED,
        outcome=out_canon,
        safe_message=res.message,
        observed_state=obs,
        warnings=list(res.warnings),
        error_code=res.error_code or "SEARCH_NAVIGATION_FAILED",
        duration_ms=res.duration_ms,
        side_effect_possible=(out_canon == ActionOutcome.UNVERIFIED),
        verification={"method": "search_destination_and_query_readback", "verified": False},
    )


def _handle_search_google(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _search_service(ctx)
    cfg = _cfg_mgr_for(ctx).get_config()
    mode = str(req.arguments.get("browser_mode") or cfg.search.default_browser_mode)
    timeout_s = (req.requested_timeout_ms / 1000.0) if req.requested_timeout_ms else None
    res = svc.execute_search(
        SearchRequest(
            request_id=req.request_id,
            provider_id="google",
            query=req.arguments["query"],
            browser_mode=mode,
            dry_run=req.dry_run,
            timeout_seconds=timeout_s,
        ),
        cancellation_token=ctx.cancellation_token,
    )
    return _search_result_to_action_result(
        req, res, include_sensitive_urls=bool(cfg.search.log_full_search_urls)
    )


def _handle_search_youtube(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _search_service(ctx)
    cfg = _cfg_mgr_for(ctx).get_config()
    mode = str(req.arguments.get("browser_mode") or cfg.search.default_browser_mode)
    timeout_s = (req.requested_timeout_ms / 1000.0) if req.requested_timeout_ms else None
    res = svc.execute_search(
        SearchRequest(
            request_id=req.request_id,
            provider_id="youtube",
            query=req.arguments["query"],
            browser_mode=mode,
            dry_run=req.dry_run,
            timeout_seconds=timeout_s,
        ),
        cancellation_token=ctx.cancellation_token,
    )
    return _search_result_to_action_result(
        req, res, include_sensitive_urls=bool(cfg.search.log_full_search_urls)
    )


def _handle_search_generic(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _search_service(ctx)
    cfg = _cfg_mgr_for(ctx).get_config()
    prov = str(req.arguments.get("provider") or cfg.search.default_provider)
    mode = str(req.arguments.get("browser_mode") or cfg.search.default_browser_mode)
    timeout_s = (req.requested_timeout_ms / 1000.0) if req.requested_timeout_ms else None
    res = svc.execute_search(
        SearchRequest(
            request_id=req.request_id,
            provider_id=prov,
            query=req.arguments["query"],
            browser_mode=mode,
            dry_run=req.dry_run,
            timeout_seconds=timeout_s,
        ),
        cancellation_token=ctx.cancellation_token,
    )
    return _search_result_to_action_result(
        req, res, include_sensitive_urls=bool(cfg.search.log_full_search_urls)
    )


def _handle_search_status(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _search_service(ctx)
    cfg = _cfg_mgr_for(ctx).get_config()
    providers = [p.to_dict() for p in svc.list_providers()]
    default_p = svc.get_default_provider().provider_id
    state = svc.get_session_state()
    summary = state.to_safe_summary(include_query_text=True)
    summary["last_per_provider"] = dict(state.last_per_provider)
    summary["default_provider"] = default_p
    summary["providers"] = providers
    if state.last_verified_provider and state.last_verified_query:
        msg = (
            f"Last verified search was '{state.last_verified_query}' on "
            f"{state.last_verified_provider.title()} ({state.last_verified_mode})."
        )
    else:
        msg = "Current session mein koi verified search available nahi hai."
    _unused = cfg
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=msg,
        observed_state=summary,
        verification={"method": "SEARCH_SESSION_OBSERVATION", "verified": True},
    )


def _handle_repeat_search(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _search_service(ctx)
    cfg = _cfg_mgr_for(ctx).get_config()
    try:
        res = svc.repeat_last_search(
            provider_id=req.arguments.get("provider"),
            request_id=req.request_id,
            browser_mode=req.arguments.get("browser_mode"),
            dry_run=req.dry_run,
            cancellation_token=ctx.cancellation_token,
        )
    except SearchContextError as exc:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.TARGET_NOT_FOUND,
            safe_message=str(exc),
            error_code=exc.error_code,
            verification={"method": "SEARCH_SESSION_OBSERVATION", "verified": False},
        )
    return _search_result_to_action_result(
        req, res, include_sensitive_urls=bool(cfg.search.log_full_search_urls)
    )


def _handle_clear_search_context(req: ToolRequest, ctx: Any) -> ActionResult:
    svc = _search_service(ctx)
    if req.dry_run:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message="Dry-run: would clear in-memory session search context.",
            observed_state={"cleared": False},
            verification={"method": "SEARCH_SESSION_OBSERVATION", "verified": False},
        )
    out = svc.clear_session_state()
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=out["message"],
        observed_state=out,
        verification={"method": "SEARCH_SESSION_OBSERVATION", "verified": True},
    )


# --- Browser Media & Tab Adapters (Phase 03, Part 3.4) ---

def _browser_media_service(ctx: Any):
    svc = ctx.services.get("browser_media")
    if svc is not None:
        return svc
    return _browser_service(ctx).browser_media


def _browser_tabs_service(ctx: Any):
    svc = ctx.services.get("browser_tabs")
    if svc is not None:
        return svc
    return _browser_service(ctx).tabs


def _browser_history_service(ctx: Any):
    svc = ctx.services.get("browser_history")
    if svc is not None:
        return svc
    return _browser_service(ctx).history


def _media_action_to_action_result(
    req: ToolRequest,
    res: MediaActionResult,
    method: str = "BROWSER_MEDIA_STATE_VERIFICATION",
) -> ActionResult:
    obs = res.to_dict()
    if res.status == MediaOperationStatus.DRY_RUN:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            duration_ms=res.duration_ms,
            verification={"method": method, "verified": False, "level": res.verification_level.value},
        )
    if res.status == MediaOperationStatus.SUCCESS:
        verified = res.verification_level in {
            MediaVerificationLevel.PLAYBACK_VERIFIED,
            MediaVerificationLevel.OBSERVED_ONLY,
        }
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED if verified else ActionOutcome.UNVERIFIED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            duration_ms=res.duration_ms,
            side_effect_possible=req.tool_id != "browser.media_status",
            verification={"method": method, "verified": verified, "level": res.verification_level.value},
        )
    if res.status == MediaOperationStatus.CANCELLED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.CANCELLED,
            outcome=ActionOutcome.CANCELLED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            error_code=res.error_code or "MEDIA_OPERATION_CANCELLED",
            duration_ms=res.duration_ms,
            verification={"method": method, "verified": False, "level": res.verification_level.value},
        )
    if res.status == MediaOperationStatus.PARTIAL:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.UNVERIFIED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            error_code=res.error_code or "MEDIA_PROGRESS_NOT_VERIFIED",
            duration_ms=res.duration_ms,
            side_effect_possible=True,
            verification={"method": method, "verified": False, "level": res.verification_level.value},
        )

    code = res.error_code or "MEDIA_PLAY_FAILED"
    if code in {"BROWSER_FEATURE_DISABLED", "FEATURE_DISABLED"}:
        out_canon = ActionOutcome.FEATURE_DISABLED
    elif code in {"MEDIA_UNVERIFIED_FOCUS_BLOCKED"}:
        out_canon = ActionOutcome.PERMISSION_DENIED
    elif code in {"MEDIA_VOLUME_INVALID", "MEDIA_SEEK_INVALID", "MEDIA_SPEED_INVALID"}:
        out_canon = ActionOutcome.INVALID_ARGUMENT
    elif code in {"MEDIA_PLAYER_NOT_FOUND", "BROWSER_SESSION_NOT_ACTIVE", "BROWSER_SESSION_DISCONNECTED", "TAB_NOT_FOUND"}:
        out_canon = ActionOutcome.TARGET_NOT_FOUND
    elif code == "MEDIA_TARGET_AMBIGUOUS":
        out_canon = ActionOutcome.TARGET_AMBIGUOUS
    elif code == "MEDIA_TIMEOUT":
        out_canon = ActionOutcome.TIMEOUT
    else:
        out_canon = ActionOutcome.FAILED
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.FAILED,
        outcome=out_canon,
        safe_message=res.message,
        observed_state=obs,
        warnings=list(res.warnings),
        error_code=code,
        duration_ms=res.duration_ms,
        verification={"method": method, "verified": False, "level": res.verification_level.value},
    )


def _tab_action_to_action_result(
    req: ToolRequest,
    res: TabActionResult,
    method: str = "BROWSER_TAB_OBSERVATION",
) -> ActionResult:
    obs = res.to_dict()
    if res.status == TabOperationStatus.DRY_RUN:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            duration_ms=res.duration_ms,
            verification={"method": method, "verified": False},
        )
    if res.status == TabOperationStatus.CONFIRMATION_REQUIRED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.NEEDS_CONFIRMATION,
            outcome=ActionOutcome.FAILED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            error_code=res.error_code or "TAB_CLOSE_REQUIRES_CONFIRMATION",
            duration_ms=res.duration_ms,
            verification={"method": method, "verified": False},
        )
    if res.status == TabOperationStatus.SUCCESS:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            duration_ms=res.duration_ms,
            side_effect_possible=req.tool_id != "browser.tabs_list",
            verification={"method": method, "verified": True},
        )
    if res.status == TabOperationStatus.CANCELLED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.CANCELLED,
            outcome=ActionOutcome.CANCELLED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            error_code=res.error_code or "BROWSER_CANCELLED",
            duration_ms=res.duration_ms,
            verification={"method": method, "verified": False},
        )

    code = res.error_code or "TAB_NOT_FOUND"
    if code in {"BROWSER_FEATURE_DISABLED", "TAB_OPERATION_DISABLED"}:
        out_canon = ActionOutcome.FEATURE_DISABLED
    elif code in {"TAB_NOT_FOUND", "TAB_CLOSED", "BROWSER_SESSION_NOT_ACTIVE", "BROWSER_SESSION_DISCONNECTED"}:
        out_canon = ActionOutcome.TARGET_NOT_FOUND
    elif code == "TAB_TARGET_AMBIGUOUS":
        out_canon = ActionOutcome.TARGET_AMBIGUOUS
    elif code == "TAB_STATE_STALE":
        out_canon = ActionOutcome.TARGET_CHANGED
    elif code == "TAB_INDEX_OUT_OF_RANGE":
        out_canon = ActionOutcome.INVALID_ARGUMENT
    elif code == "TAB_LIMIT_REACHED":
        out_canon = ActionOutcome.PERMISSION_DENIED
    else:
        out_canon = ActionOutcome.FAILED
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.FAILED,
        outcome=out_canon,
        safe_message=res.message,
        observed_state=obs,
        warnings=list(res.warnings),
        error_code=code,
        duration_ms=res.duration_ms,
        verification={"method": method, "verified": False},
    )


def _history_action_to_action_result(req: ToolRequest, res: HistoryNavigationResult) -> ActionResult:
    obs = res.to_dict()
    if res.status == TabOperationStatus.DRY_RUN:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            duration_ms=res.duration_ms,
            verification={"method": "BROWSER_HISTORY_OBSERVATION", "verified": False},
        )
    if res.status == TabOperationStatus.SUCCESS:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            duration_ms=res.duration_ms,
            side_effect_possible=True,
            verification={"method": "BROWSER_HISTORY_OBSERVATION", "verified": True},
        )
    if res.status == TabOperationStatus.CANCELLED:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.CANCELLED,
            outcome=ActionOutcome.CANCELLED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            error_code=res.error_code or "BROWSER_CANCELLED",
            duration_ms=res.duration_ms,
            verification={"method": "BROWSER_HISTORY_OBSERVATION", "verified": False},
        )
    code = res.error_code or "HISTORY_NAVIGATION_FAILED"
    out_canon = (
        ActionOutcome.FEATURE_DISABLED
        if code in {"BROWSER_FEATURE_DISABLED", "TAB_OPERATION_DISABLED"}
        else (
            ActionOutcome.PERMISSION_DENIED
            if "BLOCKED" in code
            else (
                ActionOutcome.TARGET_NOT_FOUND
                if code in {"BROWSER_SESSION_NOT_ACTIVE", "BROWSER_SESSION_DISCONNECTED", "TAB_NOT_FOUND"}
                else ActionOutcome.FAILED
            )
        )
    )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.FAILED,
        outcome=out_canon,
        safe_message=res.message,
        observed_state=obs,
        warnings=list(res.warnings),
        error_code=code,
        duration_ms=res.duration_ms,
        verification={"method": "BROWSER_HISTORY_OBSERVATION", "verified": False},
    )


def _bm_simple(method_name: str, *, pass_cancel: bool = False):
    def _fn(req: ToolRequest, ctx: Any) -> ActionResult:
        svc = _browser_media_service(ctx)
        kw: dict[str, Any] = {
            "page_id": req.arguments.get("page_id"),
            "media_index": req.arguments.get("media_index"),
        }
        if method_name != "status":
            kw["dry_run"] = req.dry_run
        if pass_cancel:
            kw["cancellation_token"] = ctx.cancellation_token
        res = getattr(svc, method_name)(**kw)
        return _media_action_to_action_result(req, res)

    return _fn


def _handle_bm_set_volume(req: ToolRequest, ctx: Any) -> ActionResult:
    res = _browser_media_service(ctx).set_volume(
        percent=int(req.arguments["percent"]),
        page_id=req.arguments.get("page_id"),
        media_index=req.arguments.get("media_index"),
        dry_run=req.dry_run,
    )
    return _media_action_to_action_result(req, res)


def _handle_bm_seek_relative(req: ToolRequest, ctx: Any) -> ActionResult:
    res = _browser_media_service(ctx).seek_relative(
        offset_seconds=float(req.arguments["offset_seconds"]),
        page_id=req.arguments.get("page_id"),
        media_index=req.arguments.get("media_index"),
        dry_run=req.dry_run,
    )
    return _media_action_to_action_result(req, res)


def _handle_bm_seek_to(req: ToolRequest, ctx: Any) -> ActionResult:
    res = _browser_media_service(ctx).seek_to(
        position_seconds=float(req.arguments["position_seconds"]),
        page_id=req.arguments.get("page_id"),
        media_index=req.arguments.get("media_index"),
        dry_run=req.dry_run,
    )
    return _media_action_to_action_result(req, res)


def _handle_bm_set_speed(req: ToolRequest, ctx: Any) -> ActionResult:
    res = _browser_media_service(ctx).set_speed(
        rate=float(req.arguments["rate"]),
        page_id=req.arguments.get("page_id"),
        media_index=req.arguments.get("media_index"),
        dry_run=req.dry_run,
    )
    return _media_action_to_action_result(req, res)


def _handle_tabs_list(req: ToolRequest, ctx: Any) -> ActionResult:
    res = _browser_tabs_service(ctx).list_tabs()
    return _tab_action_to_action_result(req, res)


def _handle_tabs_new(req: ToolRequest, ctx: Any) -> ActionResult:
    res = _browser_tabs_service(ctx).new_tab(
        target=req.arguments.get("target"),
        select=bool(req.arguments.get("select", True)),
        dry_run=req.dry_run,
        cancellation_token=ctx.cancellation_token,
    )
    return _tab_action_to_action_result(req, res)


def _handle_tabs_select(req: ToolRequest, ctx: Any) -> ActionResult:
    res = _browser_tabs_service(ctx).select_tab(
        page_id=req.arguments.get("page_id"),
        index=req.arguments.get("index"),
        title=req.arguments.get("title"),
        host=req.arguments.get("host"),
        dry_run=req.dry_run,
    )
    return _tab_action_to_action_result(req, res)


def _handle_tabs_next(req: ToolRequest, ctx: Any) -> ActionResult:
    res = _browser_tabs_service(ctx).next_tab(dry_run=req.dry_run)
    return _tab_action_to_action_result(req, res)


def _handle_tabs_previous(req: ToolRequest, ctx: Any) -> ActionResult:
    res = _browser_tabs_service(ctx).previous_tab(dry_run=req.dry_run)
    return _tab_action_to_action_result(req, res)


def _handle_tabs_close(req: ToolRequest, ctx: Any) -> ActionResult:
    if ctx.input_source.value in {"LOCAL_AI", "WORKFLOW"}:
        confirmed = bool(req.confirmation_reference)
    else:
        confirmed = bool(req.confirmation_reference or req.arguments.get("confirmed", False))
    res = _browser_tabs_service(ctx).close_tab(
        page_id=req.arguments.get("page_id"),
        index=req.arguments.get("index"),
        title=req.arguments.get("title"),
        host=req.arguments.get("host"),
        confirmed=confirmed,
        dry_run=req.dry_run,
    )
    return _tab_action_to_action_result(req, res)


def _handle_history(direction: str):
    def _fn(req: ToolRequest, ctx: Any) -> ActionResult:
        res = getattr(_browser_history_service(ctx), direction)(
            page_id=req.arguments.get("page_id"),
            dry_run=req.dry_run,
            cancellation_token=ctx.cancellation_token,
        )
        return _history_action_to_action_result(req, res)

    return _fn


# --- DOM Result Selection & Phase 03 Reliability Adapters (Part 3.3 prereq & 3.5) ---

def _dom_extract_to_action_result(req: ToolRequest, res: DomExtractionResult) -> ActionResult:
    obs = res.to_dict()
    if res.status == "SUCCESS":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=res.message,
            observed_state=obs,
            verification={"method": "DOM_RESULT_EXTRACTION", "verified": True},
        )
    out = (
        ActionOutcome.PERMISSION_DENIED
        if res.status == "USER_ATTENTION_REQUIRED"
        else (
            ActionOutcome.TARGET_NOT_FOUND
            if res.status == "EMPTY"
            else ActionOutcome.FAILED
        )
    )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.FAILED,
        outcome=out,
        safe_message=res.message,
        observed_state=obs,
        error_code=res.error_code or "DOM_LAYOUT_UNRECOGNIZED",
        verification={"method": "DOM_RESULT_EXTRACTION", "verified": False},
    )


def _video_result_to_action_result(req: ToolRequest, res: VideoResultActionResult) -> ActionResult:
    obs = res.to_dict()
    if res.status == "DRY_RUN":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message=res.message,
            observed_state=obs,
            duration_ms=res.duration_ms,
            verification={"method": "VIDEO_RESULT_SELECTION", "verified": False},
        )
    if res.status == "SUCCESS":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=res.message,
            observed_state=obs,
            side_effect_possible=True,
            duration_ms=res.duration_ms,
            verification={
                "method": "VIDEO_RESULT_SELECTION",
                "verified": True,
                "destination_verified": res.destination_verified,
                "playback_verified": res.playback_verified,
            },
        )
    if res.status == "PARTIAL":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.PARTIALLY_EXECUTED,
            safe_message=res.message,
            observed_state=obs,
            warnings=list(res.warnings),
            error_code=res.error_code or "VIDEO_PAGE_OPENED_PLAYBACK_PENDING",
            side_effect_possible=True,
            duration_ms=res.duration_ms,
            verification={
                "method": "VIDEO_RESULT_SELECTION",
                "verified": False,
                "destination_verified": res.destination_verified,
                "playback_verified": res.playback_verified,
            },
        )
    if res.status == "CANCELLED":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.CANCELLED,
            outcome=ActionOutcome.CANCELLED,
            safe_message=res.message,
            observed_state=obs,
            error_code=res.error_code or "CANCELLED",
            duration_ms=res.duration_ms,
            verification={"method": "VIDEO_RESULT_SELECTION", "verified": False},
        )
    out = (
        ActionOutcome.TARGET_NOT_FOUND
        if res.error_code in {"NO_ELIGIBLE_RESULTS", "EMPTY_RESULTS_CONFIRMED"}
        else (
            ActionOutcome.TARGET_CHANGED
            if res.error_code == "RESULT_STALE"
            else (
                ActionOutcome.INVALID_ARGUMENT
                if res.error_code == "INVALID_ARGUMENT"
                else ActionOutcome.FAILED
            )
        )
    )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.FAILED,
        outcome=out,
        safe_message=res.message,
        observed_state=obs,
        warnings=list(res.warnings),
        error_code=res.error_code or "DOM_LAYOUT_UNRECOGNIZED",
        duration_ms=res.duration_ms,
        verification={"method": "VIDEO_RESULT_SELECTION", "verified": False},
    )


def _handle_browser_inspect_results(req: ToolRequest, ctx: Any) -> ActionResult:
    res = _browser_service(ctx).inspect_search_results(
        page_id=req.arguments.get("page_id"),
        video_only=bool(req.arguments.get("video_only", True)),
    )
    return _dom_extract_to_action_result(req, res)


def _handle_browser_open_video_result(req: ToolRequest, ctx: Any) -> ActionResult:
    res = _browser_service(ctx).open_video_result(
        index=int(req.arguments.get("index", 1)),
        page_id=req.arguments.get("page_id"),
        dry_run=req.dry_run,
        cancellation_token=ctx.cancellation_token,
    )
    return _video_result_to_action_result(req, res)


def _handle_browser_play_result(req: ToolRequest, ctx: Any) -> ActionResult:
    res = _browser_service(ctx).play_result(
        index=int(req.arguments.get("index", 1)),
        page_id=req.arguments.get("page_id"),
        dry_run=req.dry_run,
        cancellation_token=ctx.cancellation_token,
    )
    return _video_result_to_action_result(req, res)


def _net_obs_to_action_result(req: ToolRequest, obs: NetworkObservation) -> ActionResult:
    d = obs.to_dict()
    if obs.error_code == "CANCELLED":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.CANCELLED,
            outcome=ActionOutcome.CANCELLED,
            safe_message="Network diagnostic cancelled.",
            observed_state=d,
            error_code="CANCELLED",
            verification={"method": "NETWORK_OBSERVATION", "verified": False},
        )
    if req.dry_run:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message="; ".join(obs.evidence) or "Dry-run network check ready.",
            observed_state=d,
            warnings=list(obs.warnings),
            verification={"method": "NETWORK_OBSERVATION", "verified": False},
        )
    if obs.error_code == "PERMISSION_DENIED":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.PERMISSION_DENIED,
            safe_message="; ".join(obs.evidence),
            observed_state=d,
            warnings=list(obs.warnings),
            error_code="PERMISSION_DENIED",
            verification={"method": "NETWORK_OBSERVATION", "verified": False},
        )
    if obs.error_code == "INVALID_ARGUMENT":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.INVALID_ARGUMENT,
            safe_message="; ".join(obs.evidence),
            observed_state=d,
            error_code="INVALID_ARGUMENT",
            verification={"method": "NETWORK_OBSERVATION", "verified": False},
        )
    if obs.error_code in {"DNS_ERROR", "TLS_ERROR", "CONNECTION_TIMEOUT", "CONNECTION_REFUSED", "DESTINATION_UNREACHABLE", "INTERNET_UNAVAILABLE_LIKELY"}:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.FAILED,
            outcome=ActionOutcome.FAILED,
            safe_message="; ".join(obs.evidence),
            observed_state=d,
            warnings=list(obs.warnings),
            error_code=obs.error_code,
            verification={"method": "NETWORK_OBSERVATION", "verified": True},
        )
    msg = (
        f"Network status={obs.connectivity_classification.value} (confidence={obs.confidence}, active_ifaces={obs.active_interface_count})."
        if obs.connectivity_classification != ConnectivityClassification.NO_ACTIVE_INTERFACE
        else "No operational external network interface detected; local JARVIS functions remain active."
    )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=msg,
        observed_state=d,
        warnings=list(obs.warnings),
        verification={"method": "NETWORK_OBSERVATION", "verified": True},
    )


def _handle_network_status(req: ToolRequest, ctx: Any) -> ActionResult:
    obs = _browser_service(ctx).network_status(destination_host=req.arguments.get("destination_host"))
    return _net_obs_to_action_result(req, obs)


def _handle_network_diagnose(req: ToolRequest, ctx: Any) -> ActionResult:
    # Only interactive trusted users can set authorized probe (never AI provenance silently)
    if ctx.input_source.value in {"LOCAL_AI", "WORKFLOW"}:
        authorized = bool(req.confirmation_reference)
    else:
        authorized = bool(ctx.user_authorization or req.confirmation_reference or req.arguments.get("authorized", False))
    snap_cfg = ctx.config_snapshot.config if getattr(ctx, "config_snapshot", None) is not None else None
    allow_ext = bool(snap_cfg.network.allow_external_probes) if snap_cfg is not None else None
    obs = _browser_service(ctx).network_diagnose(
        provider=req.arguments.get("provider"),
        authorized=authorized,
        allow_external_probes=allow_ext,
        dry_run=req.dry_run,
        cancellation_token=ctx.cancellation_token,
    )
    return _net_obs_to_action_result(req, obs)


def _handle_failure_status(req: ToolRequest, ctx: Any) -> ActionResult:
    st = _browser_service(ctx).failure_status()
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=st["message"],
        observed_state=st,
        verification={"method": "FAILURE_STATE_OBSERVATION", "verified": True},
    )


def _handle_recovery_status(req: ToolRequest, ctx: Any) -> ActionResult:
    st = _browser_service(ctx).recovery_status()
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=st["message"],
        observed_state=st,
        verification={"method": "RECOVERY_STATE_OBSERVATION", "verified": True},
    )


def _handle_recovery_reinspect(req: ToolRequest, ctx: Any) -> ActionResult:
    res = _browser_service(ctx).recovery_reinspect(dry_run=req.dry_run)
    st = res.get("status")
    if st == "DRY_RUN":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message=res["message"],
            observed_state=res,
            verification={"method": "BROWSER_PAGE_REINSPECTION", "verified": False},
        )
    if st == "SUCCESS":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.VERIFIED,
            safe_message=res["message"],
            observed_state=res,
            verification={"method": "BROWSER_PAGE_REINSPECTION", "verified": True},
        )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.FAILED,
        outcome=ActionOutcome.FAILED if st != "USER_ATTENTION_REQUIRED" else ActionOutcome.PERMISSION_DENIED,
        safe_message=res["message"],
        observed_state=res,
        error_code=res.get("error_code"),
        verification={"method": "BROWSER_PAGE_REINSPECTION", "verified": True},
    )


def _handle_recovery_clear(req: ToolRequest, ctx: Any) -> ActionResult:
    if req.dry_run:
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message="Dry-run: would clear browser recovery, failure, and network cache context.",
            observed_state={"cleared": False},
            verification={"method": "RECOVERY_STATE_OBSERVATION", "verified": False},
        )
    res = _browser_service(ctx).recovery_clear_context()
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK,
        outcome=ActionOutcome.VERIFIED,
        safe_message=res["message"],
        observed_state=res,
        verification={"method": "RECOVERY_STATE_OBSERVATION", "verified": True},
    )


def _handle_recovery_restart(req: ToolRequest, ctx: Any) -> ActionResult:
    if ctx.input_source.value in {"LOCAL_AI", "WORKFLOW"}:
        confirmed = bool(req.confirmation_reference)
    else:
        confirmed = bool(req.confirmation_reference or req.arguments.get("confirmed", False))
    res = _browser_service(ctx).recovery_restart_session(
        confirmed=confirmed,
        dry_run=req.dry_run,
        cancellation_token=ctx.cancellation_token,
    )
    st = res.get("status")
    if st == "DRY_RUN":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.OK,
            outcome=ActionOutcome.DRY_RUN_COMPLETED,
            safe_message=res["message"],
            observed_state=res,
            verification={"method": "BROWSER_SESSION_RESTART", "verified": False},
        )
    if st == "CONFIRMATION_REQUIRED":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.NEEDS_CONFIRMATION,
            outcome=ActionOutcome.FAILED,
            safe_message=res["message"],
            observed_state=res,
            error_code="CONFIRMATION_REQUIRED",
            verification={"method": "BROWSER_SESSION_RESTART", "verified": False},
        )
    if st == "CANCELLED":
        return ActionResult(
            request_id=req.request_id,
            tool_id=req.tool_id,
            status=ActionResultStatus.CANCELLED,
            outcome=ActionOutcome.CANCELLED,
            safe_message=res["message"],
            observed_state=res,
            error_code="CANCELLED",
            verification={"method": "BROWSER_SESSION_RESTART", "verified": False},
        )
    return ActionResult(
        request_id=req.request_id,
        tool_id=req.tool_id,
        status=ActionResultStatus.OK if st == "SUCCESS" else ActionResultStatus.FAILED,
        outcome=ActionOutcome.VERIFIED if st == "SUCCESS" else ActionOutcome.FAILED,
        safe_message=res["message"],
        observed_state=res,
        error_code=res.get("error_code"),
        side_effect_possible=True,
        verification={"method": "BROWSER_SESSION_RESTART", "verified": st == "SUCCESS"},
    )


def build_builtin_tool_definitions() -> list[ToolDefinition]:
    """Return every verified Phase 01 & Phase 02 ToolDefinition."""
    return [
        # --- Applications ---
        ToolDefinition(
            tool_id="apps.list",
            display_name="List Applications",
            description="List supported or locally installed Windows applications.",
            category=ToolCategory.APPLICATION,
            input_schema=_schema(
                _prop("available_only", "boolean", default=False, description="Only return locally available apps."),
                _prop("category", "string", description="Optional ApplicationCategory filter."),
                _prop("refresh", "boolean", default=False, description="Force discovery cache refresh."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_apps_list,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("applications.launch",),
            required_capabilities=CapabilityRequirement(config_flag_path=("applications", "enabled")),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("APPLICATION_DISCOVERY", "Application list populated"),
            introduced_in_phase="Phase 02 (Part 2.1)",
        ),
        ToolDefinition(
            tool_id="apps.info",
            display_name="Application Info",
            description="Inspect availability and verified launch method for a registered app.",
            category=ToolCategory.APPLICATION,
            input_schema=_schema(
                _prop("alias", "string", required=True, min_length=1, max_length=100, description="Registered app ID or alias."),
                _prop("refresh", "boolean", default=False, description="Refresh discovery cache."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_apps_info,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("applications.launch",),
            required_capabilities=CapabilityRequirement(config_flag_path=("applications", "enabled")),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("APPLICATION_DISCOVERY", "Resolved app metadata returned"),
            introduced_in_phase="Phase 02 (Part 2.1)",
        ),
        ToolDefinition(
            tool_id="apps.status",
            display_name="Application Status",
            description="Check whether a registered application is installed and currently running.",
            category=ToolCategory.APPLICATION,
            input_schema=_schema(
                _prop("alias", "string", required=True, min_length=1, max_length=100, description="Registered app ID or alias."),
                _prop("refresh", "boolean", default=False, description="Refresh discovery cache."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_apps_status,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("applications.launch",),
            required_capabilities=CapabilityRequirement(config_flag_path=("applications", "enabled")),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("PROCESS_IDENTITY", "Running process observation completed"),
            introduced_in_phase="Phase 02 (Part 2.1)",
        ),
        ToolDefinition(
            tool_id="apps.open",
            display_name="Open Application",
            description="Launch a registered Windows application using approved verified paths.",
            category=ToolCategory.APPLICATION,
            input_schema=_schema(
                _prop("alias", "string", required=True, min_length=1, max_length=100, description="Registered app ID or alias."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_apps_open,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("applications.launch",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("automation", "application_launch_enabled"),
            ),
            timeout_policy=TimeoutPolicy(10.0, 30.0),
            verification_policy=VerificationPolicy("PROCESS_IDENTITY", "Verified running process or window"),
            side_effect_type=ToolSideEffectType.PROCESS_LAUNCH,
            resource_requirements=ResourceRequirements(starts_external_process=True),
            introduced_in_phase="Phase 02 (Part 2.1)",
        ),
        # --- Windows ---
        ToolDefinition(
            tool_id="windows.list",
            display_name="List Windows",
            description="List manageable top-level desktop windows.",
            category=ToolCategory.WINDOW,
            input_schema=_schema(
                _prop("app", "string", min_length=1, max_length=100, description="Optional app filter."),
                _prop("only_minimized", "boolean", default=False, description="Only return minimized windows."),
                _prop("only_maximized", "boolean", default=False, description="Only return maximized windows."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_windows_list,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("windows.inspect",),
            required_capabilities=CapabilityRequirement(config_flag_path=("window_management", "enabled")),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("WINDOW_STATE", "Enumerated active windows"),
            introduced_in_phase="Phase 02 (Part 2.2)",
        ),
        ToolDefinition(
            tool_id="windows.active",
            display_name="Active Window",
            description="Inspect the current foreground Windows desktop window.",
            category=ToolCategory.WINDOW,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_windows_active,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("windows.inspect",),
            required_capabilities=CapabilityRequirement(config_flag_path=("window_management", "enabled")),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("FOREGROUND_WINDOW", "Observed foreground HWND"),
            introduced_in_phase="Phase 02 (Part 2.2)",
        ),
        ToolDefinition(
            tool_id="windows.inspect",
            display_name="Inspect Window",
            description="Resolve and inspect state/bounds of a target window (app alias or W1..Wn).",
            category=ToolCategory.WINDOW,
            input_schema=_schema(_prop("target", "string", required=True, min_length=1, max_length=120, description="Window ID (e.g. W1) or app alias.")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_windows_inspect,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("windows.inspect",),
            required_capabilities=CapabilityRequirement(config_flag_path=("window_management", "enabled")),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("WINDOW_STATE", "Target window metadata retrieved"),
            introduced_in_phase="Phase 02 (Part 2.2)",
        ),
        ToolDefinition(
            tool_id="windows.focus",
            display_name="Focus Window",
            description="Bring a verified non-protected window to the foreground.",
            category=ToolCategory.WINDOW,
            input_schema=_schema(_prop("window_id", "string", required=True, min_length=1, max_length=120, description="Window ID (e.g. W1) or app alias.")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_win_action_handler("focus", "FOREGROUND_WINDOW"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("windows.manage",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "window_management_enabled")),
            timeout_policy=TimeoutPolicy(3.0, 15.0),
            verification_policy=VerificationPolicy("FOREGROUND_WINDOW", "Target HWND confirmed in foreground"),
            side_effect_type=ToolSideEffectType.WINDOW_STATE,
            introduced_in_phase="Phase 02 (Part 2.2)",
        ),
        ToolDefinition(
            tool_id="windows.minimize",
            display_name="Minimize Window",
            description="Minimize a verified target window.",
            category=ToolCategory.WINDOW,
            input_schema=_schema(_prop("window_id", "string", required=True, min_length=1, max_length=120, description="Window ID or app alias.")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_win_action_handler("minimize", "WINDOW_STATE"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("windows.manage",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "window_management_enabled")),
            timeout_policy=TimeoutPolicy(3.0, 15.0),
            verification_policy=VerificationPolicy("WINDOW_STATE", "Window observed minimized"),
            side_effect_type=ToolSideEffectType.WINDOW_STATE,
            introduced_in_phase="Phase 02 (Part 2.2)",
        ),
        ToolDefinition(
            tool_id="windows.maximize",
            display_name="Maximize Window",
            description="Maximize a verified target window.",
            category=ToolCategory.WINDOW,
            input_schema=_schema(_prop("window_id", "string", required=True, min_length=1, max_length=120, description="Window ID or app alias.")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_win_action_handler("maximize", "WINDOW_STATE"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("windows.manage",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "window_management_enabled")),
            timeout_policy=TimeoutPolicy(3.0, 15.0),
            verification_policy=VerificationPolicy("WINDOW_STATE", "Window observed maximized"),
            side_effect_type=ToolSideEffectType.WINDOW_STATE,
            introduced_in_phase="Phase 02 (Part 2.2)",
        ),
        ToolDefinition(
            tool_id="windows.restore",
            display_name="Restore Window",
            description="Restore a minimized or maximized window to normal size.",
            category=ToolCategory.WINDOW,
            input_schema=_schema(_prop("window_id", "string", required=True, min_length=1, max_length=120, description="Window ID or app alias.")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_win_action_handler("restore", "WINDOW_STATE"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("windows.manage",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "window_management_enabled")),
            timeout_policy=TimeoutPolicy(3.0, 15.0),
            verification_policy=VerificationPolicy("WINDOW_STATE", "Window observed in normal state"),
            side_effect_type=ToolSideEffectType.WINDOW_STATE,
            introduced_in_phase="Phase 02 (Part 2.2)",
        ),
        ToolDefinition(
            tool_id="windows.move",
            display_name="Move Window",
            description="Move a verified window within valid monitor work-area bounds.",
            category=ToolCategory.WINDOW,
            input_schema=_schema(
                _prop("window_id", "string", required=True, min_length=1, max_length=120, description="Window ID or app alias."),
                _prop("x", "integer", required=True, min_value=-10000, max_value=10000, description="Destination X."),
                _prop("y", "integer", required=True, min_value=-10000, max_value=10000, description="Destination Y."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_win_action_handler("move", "WINDOW_STATE", "x", "y"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("windows.manage",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "window_management_enabled")),
            timeout_policy=TimeoutPolicy(3.0, 15.0),
            verification_policy=VerificationPolicy("WINDOW_STATE", "Updated window position observed"),
            side_effect_type=ToolSideEffectType.WINDOW_STATE,
            introduced_in_phase="Phase 02 (Part 2.2)",
        ),
        ToolDefinition(
            tool_id="windows.resize",
            display_name="Resize Window",
            description="Resize a verified window to bounded width and height.",
            category=ToolCategory.WINDOW,
            input_schema=_schema(
                _prop("window_id", "string", required=True, min_length=1, max_length=120, description="Window ID or app alias."),
                _prop("width", "integer", required=True, min_value=100, max_value=10000, description="Width in px."),
                _prop("height", "integer", required=True, min_value=100, max_value=10000, description="Height in px."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_win_action_handler("resize", "WINDOW_STATE", "width", "height"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("windows.manage",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "window_management_enabled")),
            timeout_policy=TimeoutPolicy(3.0, 15.0),
            verification_policy=VerificationPolicy("WINDOW_STATE", "Updated window bounds observed"),
            side_effect_type=ToolSideEffectType.WINDOW_STATE,
            introduced_in_phase="Phase 02 (Part 2.2)",
        ),
        ToolDefinition(
            tool_id="windows.place",
            display_name="Place Window",
            description="Snap or center a window within its active monitor work area.",
            category=ToolCategory.WINDOW,
            input_schema=_schema(
                _prop("window_id", "string", required=True, min_length=1, max_length=120, description="Window ID or app alias."),
                _prop(
                    "preset",
                    "string",
                    required=True,
                    enum_values=("LEFT_HALF", "RIGHT_HALF", "CENTER", "TOP_LEFT", "TOP_RIGHT", "BOTTOM_LEFT", "BOTTOM_RIGHT"),
                    description="Placement preset.",
                ),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_win_action_handler("place", "WINDOW_STATE", "preset"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("windows.manage",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "window_management_enabled")),
            timeout_policy=TimeoutPolicy(3.0, 15.0),
            verification_policy=VerificationPolicy("WINDOW_STATE", "Placed window bounds observed"),
            side_effect_type=ToolSideEffectType.WINDOW_STATE,
            introduced_in_phase="Phase 02 (Part 2.2)",
        ),
        ToolDefinition(
            tool_id="windows.move_to_monitor",
            display_name="Move Window to Monitor",
            description="Move a window onto a specified display monitor (1, 2, primary).",
            category=ToolCategory.WINDOW,
            input_schema=_schema(
                _prop("window_id", "string", required=True, min_length=1, max_length=120, description="Window ID or app alias."),
                _prop("monitor", "string", required=True, min_length=1, max_length=32, description="Monitor ID or index."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_win_action_handler("move_to_monitor", "WINDOW_STATE", "monitor"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("windows.manage",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "window_management_enabled")),
            timeout_policy=TimeoutPolicy(3.0, 15.0),
            verification_policy=VerificationPolicy("WINDOW_STATE", "Target window observed on target monitor"),
            side_effect_type=ToolSideEffectType.WINDOW_STATE,
            introduced_in_phase="Phase 02 (Part 2.2)",
        ),
        ToolDefinition(
            tool_id="windows.close",
            display_name="Close Window",
            description="Gracefully close a verified window via WM_CLOSE (requires confirmation).",
            category=ToolCategory.WINDOW,
            input_schema=_schema(_prop("window_id", "string", required=True, min_length=1, max_length=120, description="Window ID or app alias.")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_win_action_handler("close", "WINDOW_STATE"),
            risk_level=ToolRiskLevel.DISRUPTIVE,
            required_permissions=("windows.close",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "window_management_enabled")),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("WINDOW_STATE", "Original target window closure observed"),
            confirmation_policy=ConfirmationPolicy(always_required=True, scope="window_close"),
            side_effect_type=ToolSideEffectType.WINDOW_CLOSE,
            introduced_in_phase="Phase 02 (Part 2.2)",
        ),
        ToolDefinition(
            tool_id="monitors.list",
            display_name="List Monitors",
            description="List connected display monitors, DPI, and work areas.",
            category=ToolCategory.DISPLAY,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=lambda req, ctx: ActionResult(
                request_id=req.request_id,
                tool_id=req.tool_id,
                status=ActionResultStatus.OK,
                outcome=ActionOutcome.VERIFIED,
                safe_message="Connected monitors listed.",
                observed_state={"monitors": [m.to_dict() for m in _windows_service(ctx).list_monitors()]},
                verification={"method": "MONITOR_DISCOVERY", "verified": True},
            ),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("windows.inspect",),
            required_capabilities=CapabilityRequirement(),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("MONITOR_DISCOVERY", "Display monitor rects enumerated"),
            introduced_in_phase="Phase 02 (Part 2.2)",
        ),
        # --- Mouse ---
        ToolDefinition(
            tool_id="mouse.position",
            display_name="Mouse Position",
            description="Read the current desktop cursor coordinates and active monitor.",
            category=ToolCategory.MOUSE,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_mouse_position,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("input.mouse",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "keyboard_mouse_enabled")),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("CURSOR_POSITION", "GetCursorPos coordinates retrieved"),
            introduced_in_phase="Phase 02 (Part 2.3)",
        ),
        ToolDefinition(
            tool_id="mouse.move",
            display_name="Move Mouse",
            description="Move the cursor smoothly to validated screen or window-client coordinates.",
            category=ToolCategory.MOUSE,
            input_schema=_schema(
                _prop("x", "integer", required=True, min_value=-10000, max_value=10000, description="X coordinate."),
                _prop("y", "integer", required=True, min_value=-10000, max_value=10000, description="Y coordinate."),
                _prop("target", "string", min_length=1, max_length=120, description="Optional window target."),
                _prop("coordinate_space", "string", default="DESKTOP_ABSOLUTE", enum_values=("DESKTOP_ABSOLUTE", "WINDOW_CLIENT"), description="Coordinate frame."),
                _prop("duration_seconds", "number", min_value=0.0, max_value=3.0, description="Smooth movement duration."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_mouse_move,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("input.mouse",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "keyboard_mouse_enabled"), requires_desktop_input=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("CURSOR_POSITION", "Final cursor position verified"),
            side_effect_type=ToolSideEffectType.DESKTOP_INPUT,
            resource_requirements=ResourceRequirements(requires_exclusive_input=True),
            introduced_in_phase="Phase 02 (Part 2.3)",
        ),
        ToolDefinition(
            tool_id="mouse.move_relative",
            display_name="Move Mouse Relative",
            description="Move the cursor relative to current position by bounded (dx, dy) offsets.",
            category=ToolCategory.MOUSE,
            input_schema=_schema(
                _prop("dx", "integer", required=True, min_value=-10000, max_value=10000, description="Delta X."),
                _prop("dy", "integer", required=True, min_value=-10000, max_value=10000, description="Delta Y."),
                _prop("duration_seconds", "number", min_value=0.0, max_value=3.0, description="Smooth duration."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_mouse_move_relative,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("input.mouse",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "keyboard_mouse_enabled"), requires_desktop_input=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("CURSOR_POSITION", "Updated cursor coordinates observed"),
            side_effect_type=ToolSideEffectType.DESKTOP_INPUT,
            resource_requirements=ResourceRequirements(requires_exclusive_input=True),
            introduced_in_phase="Phase 02 (Part 2.3)",
        ),
        ToolDefinition(
            tool_id="mouse.click",
            display_name="Mouse Click",
            description="Perform bounded mouse click(s) at coordinates or current cursor position.",
            category=ToolCategory.MOUSE,
            input_schema=_schema(
                _prop("button", "string", default="LEFT", enum_values=("LEFT", "RIGHT", "MIDDLE"), description="Mouse button."),
                _prop("x", "integer", min_value=-10000, max_value=10000, description="Optional X."),
                _prop("y", "integer", min_value=-10000, max_value=10000, description="Optional Y."),
                _prop("target", "string", min_length=1, max_length=120, description="Optional expected window target."),
                _prop("count", "integer", default=1, min_value=1, max_value=10, description="Click count."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_mouse_click,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("input.mouse",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "keyboard_mouse_enabled"), requires_desktop_input=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("INPUT_EVENT_SUBMISSION", "Win32 click events submitted to non-protected target"),
            side_effect_type=ToolSideEffectType.DESKTOP_INPUT,
            resource_requirements=ResourceRequirements(requires_exclusive_input=True),
            introduced_in_phase="Phase 02 (Part 2.3)",
        ),
        ToolDefinition(
            tool_id="mouse.double_click",
            display_name="Mouse Double Click",
            description="Double-click at coordinates or current cursor position.",
            category=ToolCategory.MOUSE,
            input_schema=_schema(
                _prop("x", "integer", min_value=-10000, max_value=10000, description="Optional X."),
                _prop("y", "integer", min_value=-10000, max_value=10000, description="Optional Y."),
                _prop("target", "string", min_length=1, max_length=120, description="Optional expected window target."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_mouse_double_click,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("input.mouse",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "keyboard_mouse_enabled"), requires_desktop_input=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("INPUT_EVENT_SUBMISSION", "Win32 double-click events submitted"),
            side_effect_type=ToolSideEffectType.DESKTOP_INPUT,
            resource_requirements=ResourceRequirements(requires_exclusive_input=True),
            introduced_in_phase="Phase 02 (Part 2.3)",
        ),
        ToolDefinition(
            tool_id="mouse.scroll",
            display_name="Mouse Scroll",
            description="Scroll vertically or horizontally in bounded wheel steps.",
            category=ToolCategory.MOUSE,
            input_schema=_schema(
                _prop("direction", "string", default="down", enum_values=("up", "down", "left", "right"), description="Scroll direction."),
                _prop("steps", "integer", default=3, min_value=1, max_value=20, description="Wheel steps."),
                _prop("target", "string", min_length=1, max_length=120, description="Optional target window."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_mouse_scroll,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("input.mouse",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "keyboard_mouse_enabled"), requires_desktop_input=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("INPUT_EVENT_SUBMISSION", "Scroll wheel events submitted"),
            side_effect_type=ToolSideEffectType.DESKTOP_INPUT,
            resource_requirements=ResourceRequirements(requires_exclusive_input=True),
            introduced_in_phase="Phase 02 (Part 2.3)",
        ),
        ToolDefinition(
            tool_id="mouse.drag",
            display_name="Mouse Drag",
            description="Drag the left mouse button smoothly between two points inside one window.",
            category=ToolCategory.MOUSE,
            input_schema=_schema(
                _prop("start_x", "integer", required=True, min_value=-10000, max_value=10000, description="Start X."),
                _prop("start_y", "integer", required=True, min_value=-10000, max_value=10000, description="Start Y."),
                _prop("end_x", "integer", required=True, min_value=-10000, max_value=10000, description="End X."),
                _prop("end_y", "integer", required=True, min_value=-10000, max_value=10000, description="End Y."),
                _prop("duration_seconds", "number", default=0.3, min_value=0.05, max_value=3.0, description="Drag duration."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_mouse_drag,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("input.mouse",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "keyboard_mouse_enabled"), requires_desktop_input=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("CURSOR_POSITION", "End cursor position observed after button release"),
            side_effect_type=ToolSideEffectType.DESKTOP_INPUT,
            resource_requirements=ResourceRequirements(requires_exclusive_input=True),
            introduced_in_phase="Phase 02 (Part 2.3)",
        ),
        # --- Keyboard ---
        ToolDefinition(
            tool_id="keyboard.press",
            display_name="Press Key",
            description="Send an allowlisted single key press into a verified foreground window.",
            category=ToolCategory.KEYBOARD,
            input_schema=_schema(
                _prop("key", "string", required=True, min_length=1, max_length=32, description="Canonical key name."),
                _prop("target", "string", required=True, min_length=1, max_length=120, description="Target app or W-ID."),
                _prop("count", "integer", default=1, min_value=1, max_value=20, description="Press count."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_keyboard_press,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("input.keyboard",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "keyboard_mouse_enabled"), requires_desktop_input=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("INPUT_EVENT_SUBMISSION", "Win32 key events submitted"),
            side_effect_type=ToolSideEffectType.DESKTOP_INPUT,
            resource_requirements=ResourceRequirements(requires_exclusive_input=True),
            introduced_in_phase="Phase 02 (Part 2.3)",
        ),
        ToolDefinition(
            tool_id="keyboard.repeat",
            display_name="Repeat Key",
            description="Repeat an allowlisted key press up to bounded count in a target window.",
            category=ToolCategory.KEYBOARD,
            input_schema=_schema(
                _prop("key", "string", required=True, min_length=1, max_length=32, description="Canonical key name."),
                _prop("target", "string", required=True, min_length=1, max_length=120, description="Target app or W-ID."),
                _prop("count", "integer", required=True, min_value=1, max_value=20, description="Repeat count."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_keyboard_press,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("input.keyboard",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "keyboard_mouse_enabled"), requires_desktop_input=True),
            timeout_policy=TimeoutPolicy(10.0, 20.0),
            verification_policy=VerificationPolicy("INPUT_EVENT_SUBMISSION", "Repeated key events submitted"),
            side_effect_type=ToolSideEffectType.DESKTOP_INPUT,
            resource_requirements=ResourceRequirements(requires_exclusive_input=True),
            introduced_in_phase="Phase 02 (Part 2.3)",
        ),
        ToolDefinition(
            tool_id="keyboard.shortcut",
            display_name="Keyboard Shortcut",
            description="Execute an approved keyboard shortcut inside a verified foreground window.",
            category=ToolCategory.KEYBOARD,
            input_schema=_schema(
                _prop("shortcut", "string", required=True, min_length=3, max_length=32, description="Allowlisted shortcut e.g. ctrl+c."),
                _prop("target", "string", required=True, min_length=1, max_length=120, description="Target app or W-ID."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_keyboard_shortcut,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("input.keyboard",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "keyboard_mouse_enabled"), requires_desktop_input=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("INPUT_EVENT_SUBMISSION", "Approved shortcut events submitted"),
            side_effect_type=ToolSideEffectType.DESKTOP_INPUT,
            resource_requirements=ResourceRequirements(requires_exclusive_input=True),
            introduced_in_phase="Phase 02 (Part 2.3)",
        ),
        ToolDefinition(
            tool_id="keyboard.type_text",
            display_name="Type Text",
            description="Type literal Unicode text safely into a verified foreground non-terminal editor.",
            category=ToolCategory.KEYBOARD,
            input_schema=_schema(
                _prop("target", "string", required=True, min_length=1, max_length=120, description="Target app or W-ID."),
                _prop("text", "string", required=True, min_length=1, max_length=2000, sensitive=True, description="Literal Unicode text payload."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_keyboard_type_text,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("input.keyboard",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("automation", "keyboard_mouse_enabled"), requires_desktop_input=True),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy("INPUT_EVENT_SUBMISSION", "UTF-16 Unicode events submitted cleanly"),
            side_effect_type=ToolSideEffectType.DESKTOP_INPUT,
            resource_requirements=ResourceRequirements(requires_exclusive_input=True),
            introduced_in_phase="Phase 02 (Part 2.3)",
        ),
        # --- Audio ---
        ToolDefinition(
            tool_id="audio.get_volume",
            display_name="Get Volume",
            description="Read actual master output volume and mute status from default playback device.",
            category=ToolCategory.AUDIO,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_audio("get_volume"),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("audio.read",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("audio", "enabled"), requires_pycaw=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("AUDIO_ENDPOINT_READBACK", "Actual endpoint scalar retrieved"),
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="audio.set_volume",
            display_name="Set Volume",
            description="Set default playback endpoint volume (0..100) and verify via read-back.",
            category=ToolCategory.AUDIO,
            input_schema=_schema(_prop("percent", "number", required=True, min_value=0, max_value=100, description="Target volume percentage (0..100).")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_audio("set_volume"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("audio.modify",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("audio", "enabled"), requires_pycaw=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("AUDIO_ENDPOINT_READBACK", "Endpoint volume read-back matches within tolerance"),
            confirmation_policy=ConfirmationPolicy(conditional_on="percent > high_volume_threshold_percent", scope="high_volume"),
            side_effect_type=ToolSideEffectType.SYSTEM_AUDIO,
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="audio.increase_volume",
            display_name="Increase Volume",
            description="Increase playback volume by bounded percentage points with read-back.",
            category=ToolCategory.AUDIO,
            input_schema=_schema(_prop("step", "number", min_value=1, max_value=50, description="Percentage points to increase.")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_audio("increase_volume"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("audio.modify",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("audio", "enabled"), requires_pycaw=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("AUDIO_ENDPOINT_READBACK", "Updated endpoint volume observed"),
            confirmation_policy=ConfirmationPolicy(conditional_on="target > high_volume_threshold_percent", scope="high_volume"),
            side_effect_type=ToolSideEffectType.SYSTEM_AUDIO,
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="audio.decrease_volume",
            display_name="Decrease Volume",
            description="Decrease playback volume by bounded percentage points with read-back.",
            category=ToolCategory.AUDIO,
            input_schema=_schema(_prop("step", "number", min_value=1, max_value=50, description="Percentage points to decrease.")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_audio("decrease_volume"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("audio.modify",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("audio", "enabled"), requires_pycaw=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("AUDIO_ENDPOINT_READBACK", "Updated endpoint volume observed"),
            side_effect_type=ToolSideEffectType.SYSTEM_AUDIO,
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="audio.get_mute",
            display_name="Get Mute State",
            description="Read actual mute state from default playback endpoint.",
            category=ToolCategory.AUDIO,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_audio("get_mute"),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("audio.read",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("audio", "enabled"), requires_pycaw=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("AUDIO_ENDPOINT_READBACK", "Mute state observed"),
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="audio.mute",
            display_name="Mute Audio",
            description="Mute default playback endpoint and verify mute state via read-back.",
            category=ToolCategory.AUDIO,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_audio("mute"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("audio.modify",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("audio", "enabled"), requires_pycaw=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("AUDIO_ENDPOINT_READBACK", "Endpoint muted=true confirmed"),
            side_effect_type=ToolSideEffectType.SYSTEM_AUDIO,
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="audio.unmute",
            display_name="Unmute Audio",
            description="Unmute default playback endpoint with high-volume confirmation guard.",
            category=ToolCategory.AUDIO,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_audio("unmute"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("audio.modify",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("audio", "enabled"), requires_pycaw=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("AUDIO_ENDPOINT_READBACK", "Endpoint muted=false confirmed"),
            confirmation_policy=ConfirmationPolicy(conditional_on="stored_volume > high_volume_threshold_percent", scope="high_volume"),
            side_effect_type=ToolSideEffectType.SYSTEM_AUDIO,
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="audio.list_devices",
            display_name="List Audio Devices",
            description="List playback audio endpoints and active default device (read-only).",
            category=ToolCategory.AUDIO,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_audio("list_devices"),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("audio.read",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("audio", "enabled"), requires_pycaw=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("AUDIO_ENDPOINT_READBACK", "Playback devices enumerated"),
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        # --- Display Brightness ---
        ToolDefinition(
            tool_id="display.list",
            display_name="List Displays",
            description="Inspect displays and Windows brightness support (WMI/DXVA2).",
            category=ToolCategory.DISPLAY,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_display("list"),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("display.modify",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("display", "enabled"), requires_display_brightness=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("DISPLAY_BRIGHTNESS_READBACK", "Displays enumerated"),
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="display.get_brightness",
            display_name="Get Brightness",
            description="Read current display brightness percentage when supported.",
            category=ToolCategory.DISPLAY,
            input_schema=_schema(_prop("target_display", "string", max_length=32, description="Optional display ID (e.g. D1).")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_display("get"),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("display.modify",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("display", "enabled"), requires_display_brightness=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("DISPLAY_BRIGHTNESS_READBACK", "Current brightness read"),
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="display.set_brightness",
            display_name="Set Brightness",
            description="Set supported display brightness with minimum visibility limit and read-back.",
            category=ToolCategory.DISPLAY,
            input_schema=_schema(
                _prop("percent", "number", required=True, min_value=10, max_value=100, description="Brightness percentage (10..100)."),
                _prop("target_display", "string", max_length=32, description="Optional display ID."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_display("set"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("display.modify",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("display", "enabled"), requires_display_brightness=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("DISPLAY_BRIGHTNESS_READBACK", "Observed brightness confirmed"),
            side_effect_type=ToolSideEffectType.DISPLAY_BRIGHTNESS,
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        # --- Battery & Power ---
        ToolDefinition(
            tool_id="battery.status",
            display_name="Battery Status",
            description="Read battery percentage, charging status, and power source.",
            category=ToolCategory.POWER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_power("battery"),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("power.read",),
            required_capabilities=CapabilityRequirement(config_flag_path=("battery", "enabled"), windows_only=False),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("BATTERY_OBSERVATION", "Battery/AC status retrieved"),
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="power.status",
            display_name="Power Status",
            description="Read AC/battery power source status.",
            category=ToolCategory.POWER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_power("power_status"),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("power.read",),
            required_capabilities=CapabilityRequirement(windows_only=False),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("POWER_OBSERVATION", "Power source status retrieved"),
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="power.lock",
            display_name="Lock Computer",
            description="Restricted lock-workstation request (disabled by default security policy).",
            category=ToolCategory.POWER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_power("lock"),
            risk_level=ToolRiskLevel.DISRUPTIVE,
            required_permissions=("power.modify",),
            required_capabilities=CapabilityRequirement(requires_power_permission="allow_lock"),
            timeout_policy=TimeoutPolicy(3.0, 5.0),
            verification_policy=VerificationPolicy("POWER_POLICY", "Policy & confirmation validated"),
            confirmation_policy=ConfirmationPolicy(always_required=True, scope="power_action"),
            side_effect_type=ToolSideEffectType.OS_POWER,
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="power.sleep",
            display_name="Sleep Computer",
            description="Restricted OS sleep request (disabled by default security policy).",
            category=ToolCategory.POWER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_power("sleep"),
            risk_level=ToolRiskLevel.DISRUPTIVE,
            required_permissions=("power.modify",),
            required_capabilities=CapabilityRequirement(requires_power_permission="allow_sleep"),
            timeout_policy=TimeoutPolicy(3.0, 5.0),
            verification_policy=VerificationPolicy("POWER_POLICY", "Policy & confirmation validated"),
            confirmation_policy=ConfirmationPolicy(always_required=True, scope="power_action"),
            side_effect_type=ToolSideEffectType.OS_POWER,
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="power.shutdown",
            display_name="Shutdown Computer",
            description="Restricted OS shutdown policy check (disabled by default security policy).",
            category=ToolCategory.POWER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_power("shutdown"),
            risk_level=ToolRiskLevel.DISRUPTIVE,
            required_permissions=("power.modify",),
            required_capabilities=CapabilityRequirement(requires_power_permission="allow_shutdown"),
            timeout_policy=TimeoutPolicy(3.0, 5.0),
            verification_policy=VerificationPolicy("POWER_POLICY", "Policy & confirmation validated"),
            confirmation_policy=ConfirmationPolicy(always_required=True, scope="power_action"),
            side_effect_type=ToolSideEffectType.OS_POWER,
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="power.restart",
            display_name="Restart Computer",
            description="Restricted OS restart policy check (disabled by default security policy).",
            category=ToolCategory.POWER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_power("restart"),
            risk_level=ToolRiskLevel.DISRUPTIVE,
            required_permissions=("power.modify",),
            required_capabilities=CapabilityRequirement(requires_power_permission="allow_restart"),
            timeout_policy=TimeoutPolicy(3.0, 5.0),
            verification_policy=VerificationPolicy("POWER_POLICY", "Policy & confirmation validated"),
            confirmation_policy=ConfirmationPolicy(always_required=True, scope="power_action"),
            side_effect_type=ToolSideEffectType.OS_POWER,
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        # --- Optional Media ---
        ToolDefinition(
            tool_id="media.status",
            display_name="Media Status",
            description="Inspect active supported Windows media playback sessions.",
            category=ToolCategory.MEDIA,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_media("status"),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("media.control",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("media", "enabled"), requires_media_api=True),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("MEDIA_SESSION_STATE", "Session state checked"),
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="media.play",
            display_name="Play Media",
            description="Resume playback on an explicitly resolved supported media session.",
            category=ToolCategory.MEDIA,
            input_schema=_schema(_prop("target", "string", max_length=100, description="Optional target media app.")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_media("play"),
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("media.control",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("media", "enabled"), requires_media_api=True),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("MEDIA_SESSION_STATE", "Playback state observed if exposed"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="media.pause",
            display_name="Pause Media",
            description="Pause playback on an explicitly resolved supported media session.",
            category=ToolCategory.MEDIA,
            input_schema=_schema(_prop("target", "string", max_length=100, description="Optional target media app.")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_media("pause"),
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("media.control",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("media", "enabled"), requires_media_api=True),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("MEDIA_SESSION_STATE", "Playback state observed if exposed"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="media.next",
            display_name="Next Media Track",
            description="Skip to next track on a supported media session.",
            category=ToolCategory.MEDIA,
            input_schema=_schema(_prop("target", "string", max_length=100, description="Optional target media app.")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_media("next"),
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("media.control",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("media", "enabled"), requires_media_api=True),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("MEDIA_SESSION_STATE", "Skip request accepted"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        ToolDefinition(
            tool_id="media.previous",
            display_name="Previous Media Track",
            description="Return to previous track on a supported media session.",
            category=ToolCategory.MEDIA,
            input_schema=_schema(_prop("target", "string", max_length=100, description="Optional target media app.")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_sys_media("previous"),
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("media.control",),
            required_capabilities=CapabilityRequirement(automation_master_required=True, config_flag_path=("media", "enabled"), requires_media_api=True),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("MEDIA_SESSION_STATE", "Previous request accepted"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 02 (Part 2.4)",
        ),
        # --- Automation Control ---
        ToolDefinition(
            tool_id="automation.stop",
            display_name="Stop Input Automation",
            description="Immediately signal cancellation and cleanup for active input automation.",
            category=ToolCategory.AUTOMATION_CONTROL,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_automation_stop,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("automation.stop",),
            required_capabilities=CapabilityRequirement(),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("EMERGENCY_STOP", "Cancellation signal dispatched"),
            introduced_in_phase="Phase 02 (Part 2.3)",
        ),
        # --- Foundation Diagnostics & System Info ---
        ToolDefinition(
            tool_id="system.memory",
            display_name="System Memory Info",
            description="Read physical RAM and page-file metrics.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_foundation_system("memory"),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("system.read",),
            required_capabilities=CapabilityRequirement(windows_only=False),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("SYSTEM_OBSERVATION", "Memory snapshot recorded"),
            introduced_in_phase="Phase 01 (Part 1.4)",
        ),
        ToolDefinition(
            tool_id="system.cpu",
            display_name="System CPU Info",
            description="Read CPU architecture, cores, and utilization.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_foundation_system("cpu"),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("system.read",),
            required_capabilities=CapabilityRequirement(windows_only=False),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("SYSTEM_OBSERVATION", "CPU metrics recorded"),
            introduced_in_phase="Phase 01 (Part 1.4)",
        ),
        ToolDefinition(
            tool_id="system.storage",
            display_name="System Storage Info",
            description="Read free storage space on Windows system and project drives.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_foundation_system("storage"),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("system.read",),
            required_capabilities=CapabilityRequirement(windows_only=False),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("SYSTEM_OBSERVATION", "Storage space recorded"),
            introduced_in_phase="Phase 01 (Part 1.4)",
        ),
        ToolDefinition(
            tool_id="system.resources",
            display_name="Resource Budgets",
            description="Inspect process RSS memory, CPU usage, and admission budget status.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_foundation_system("resources"),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("system.read",),
            required_capabilities=CapabilityRequirement(windows_only=False),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("SYSTEM_OBSERVATION", "Resource admission snapshot recorded"),
            introduced_in_phase="Phase 01 (Part 1.4)",
        ),
        ToolDefinition(
            tool_id="diagnostics.doctor",
            display_name="Diagnostics Doctor",
            description="Run non-mutating foundation and Phase 02 health checks.",
            category=ToolCategory.DIAGNOSTICS,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_foundation_system("doctor"),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("diagnostics.read",),
            required_capabilities=CapabilityRequirement(windows_only=False),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("SYSTEM_OBSERVATION", "Health check report generated"),
            introduced_in_phase="Phase 01 (Part 1.3)",
        ),
        # Browser Automation (Phase 03, Part 3.1)
        ToolDefinition(
            tool_id="browser.list_backends",
            display_name="List Browser Backends",
            description="Discover installed supported Windows browser backends and Playwright availability.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_browser_list_backends,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("browser.inspect",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("BROWSER_DISCOVERY", "Installed browsers inventoried"),
            introduced_in_phase="Phase 03 (Part 3.1)",
        ),
        ToolDefinition(
            tool_id="browser.status",
            display_name="Browser Session Status",
            description="Inspect the current JARVIS-owned managed browser session state.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_browser_status,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("browser.inspect",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(3.0, 8.0),
            verification_policy=VerificationPolicy("BROWSER_STATE_OBSERVATION", "Session snapshot recorded"),
            introduced_in_phase="Phase 03 (Part 3.1)",
        ),
        ToolDefinition(
            tool_id="browser.launch",
            display_name="Launch Managed Browser",
            description="Launch a dedicated Playwright-managed Chrome or Edge session with an isolated profile.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop(
                    "browser",
                    "string",
                    description="Target browser channel ('chrome', 'edge', or 'auto').",
                    enum_values=("chrome", "edge", "auto"),
                    max_length=24,
                ),
                _prop(
                    "profile_mode",
                    "string",
                    description="Isolated JARVIS profile lifetime ('ephemeral' or 'persistent').",
                    enum_values=("ephemeral", "persistent"),
                    max_length=24,
                ),
                _prop(
                    "headless",
                    "boolean",
                    description="Whether to launch without a visible window.",
                ),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_browser_launch,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.launch",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(15.0, 60.0),
            verification_policy=VerificationPolicy("BROWSER_SESSION_ACTIVE", "Managed session active with isolated profile"),
            side_effect_type=ToolSideEffectType.BROWSER_SESSION,
            resource_requirements=ResourceRequirements(
                workload="browser_automation",
                starts_external_process=True,
            ),
            introduced_in_phase="Phase 03 (Part 3.1)",
        ),
        ToolDefinition(
            tool_id="browser.open_url",
            display_name="Open Website or URL",
            description="Open a validated URL, domain, or curated website alias in managed mode or system default mode.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop(
                    "target",
                    "string",
                    required=True,
                    description="Safe https/http URL, valid domain, or curated website alias.",
                    min_length=1,
                    max_length=2048,
                ),
                _prop(
                    "mode",
                    "string",
                    default="managed",
                    description="Browser execution mode ('managed' Playwright or 'default' OS webbrowser).",
                    enum_values=("managed", "default"),
                    max_length=16,
                ),
                _prop(
                    "browser",
                    "string",
                    description="Optional managed browser selection ('chrome', 'edge', 'auto').",
                    enum_values=("chrome", "edge", "auto"),
                    max_length=24,
                ),
                _prop(
                    "headless",
                    "boolean",
                    description="Optional headless flag when auto-launching managed mode.",
                ),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_browser_open_url,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.navigate",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser", "enabled"),
                windows_only=True,
            ),
            timeout_policy=TimeoutPolicy(30.0, 60.0),
            verification_policy=VerificationPolicy("BROWSER_URL_OBSERVATION", "Final URL and title verified in managed mode"),
            side_effect_type=ToolSideEffectType.BROWSER_NAVIGATION,
            resource_requirements=ResourceRequirements(
                workload="browser_automation",
                starts_external_process=True,
            ),
            introduced_in_phase="Phase 03 (Part 3.1)",
        ),
        ToolDefinition(
            tool_id="browser.navigate",
            display_name="Navigate Managed Browser",
            description="Navigate the managed Playwright browser session to a validated URL, domain, or website alias.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop(
                    "url",
                    "string",
                    required=True,
                    description="Validated HTTP/HTTPS URL, valid bare domain, or curated website alias.",
                    min_length=1,
                    max_length=2048,
                ),
                _prop(
                    "auto_launch",
                    "boolean",
                    default=True,
                    description="Auto-launch an isolated managed browser session if not currently running.",
                ),
                _prop(
                    "browser",
                    "string",
                    description="Optional browser preference when auto-launching.",
                    enum_values=("chrome", "edge", "auto"),
                    max_length=24,
                ),
                _prop(
                    "headless",
                    "boolean",
                    description="Optional headless mode override when auto-launching.",
                ),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_browser_navigate,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.navigate",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(30.0, 60.0),
            verification_policy=VerificationPolicy("BROWSER_URL_OBSERVATION", "Observed final URL, status, and title"),
            side_effect_type=ToolSideEffectType.BROWSER_NAVIGATION,
            resource_requirements=ResourceRequirements(
                workload="browser_automation",
                starts_external_process=True,
            ),
            introduced_in_phase="Phase 03 (Part 3.1)",
        ),
        ToolDefinition(
            tool_id="browser.open_external_url",
            display_name="Open URL in Default Browser",
            description="Hand a validated URL to the OS default browser via stdlib webbrowser (unverified navigation).",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop(
                    "url",
                    "string",
                    required=True,
                    description="Validated HTTP/HTTPS URL, domain, or curated website alias.",
                    min_length=1,
                    max_length=2048,
                ),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_browser_open_external,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.open_external",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser", "enabled"),
                windows_only=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy(
                "WEBBROWSER_DISPATCH",
                "URL dispatched to OS default browser",
                requires_observed_state=False,
            ),
            side_effect_type=ToolSideEffectType.BROWSER_NAVIGATION,
            introduced_in_phase="Phase 03 (Part 3.1)",
        ),
        ToolDefinition(
            tool_id="browser.current_url",
            display_name="Get Current Browser URL",
            description="Read the live URL from the active JARVIS-managed browser page.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_browser_current_url,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("browser.inspect",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("BROWSER_URL_OBSERVATION", "Current URL read from page"),
            introduced_in_phase="Phase 03 (Part 3.1)",
        ),
        ToolDefinition(
            tool_id="browser.page_info",
            display_name="Get Current Page Info",
            description="Inspect live URL, title, and state of the active JARVIS-managed browser page.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_browser_page_info,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("browser.inspect",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("BROWSER_URL_OBSERVATION", "Current URL and page title read"),
            introduced_in_phase="Phase 03 (Part 3.1)",
        ),
        ToolDefinition(
            tool_id="browser.close",
            display_name="Close Managed Browser",
            description="Gracefully close only the JARVIS-owned managed browser session and release its isolated profile.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_browser_close,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.close",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(10.0, 30.0),
            verification_policy=VerificationPolicy("BROWSER_SESSION_CLOSED", "Managed browser closed cleanly"),
            side_effect_type=ToolSideEffectType.BROWSER_SESSION,
            introduced_in_phase="Phase 03 (Part 3.1)",
        ),
        # Search Tools (Phase 03, Part 3.2)
        ToolDefinition(
            tool_id="browser.search_google",
            display_name="Search Google",
            description="Search Google using a literal text query via managed or default browser navigation (does not click results).",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop(
                    "query",
                    "string",
                    required=True,
                    min_length=1,
                    max_length=300,
                    sensitive=True,
                    description="Literal search text query (preserved as data).",
                ),
                _prop(
                    "browser_mode",
                    "string",
                    description="Browser mode ('managed' Playwright or 'default' OS webbrowser).",
                    enum_values=("managed", "default"),
                    max_length=16,
                ),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_search_google,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.search", "browser.search.google"),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("search", "enabled"),
                windows_only=True,
            ),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy(
                "search_destination_and_query_readback",
                "Approved Google /search URL and decoded query match",
            ),
            side_effect_type=ToolSideEffectType.BROWSER_NAVIGATION,
            resource_requirements=ResourceRequirements(
                workload="browser_automation",
                starts_external_process=True,
            ),
            introduced_in_phase="Phase 03 (Part 3.2)",
        ),
        ToolDefinition(
            tool_id="browser.search_youtube",
            display_name="Search YouTube",
            description="Navigate to YouTube search results for a literal text query (does not select or play videos).",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop(
                    "query",
                    "string",
                    required=True,
                    min_length=1,
                    max_length=300,
                    sensitive=True,
                    description="Literal search text query (preserved as data).",
                ),
                _prop(
                    "browser_mode",
                    "string",
                    description="Browser mode ('managed' Playwright or 'default' OS webbrowser).",
                    enum_values=("managed", "default"),
                    max_length=16,
                ),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_search_youtube,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.search", "browser.search.youtube"),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("search", "enabled"),
                windows_only=True,
            ),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy(
                "search_destination_and_query_readback",
                "Approved YouTube /results URL and decoded query match",
            ),
            side_effect_type=ToolSideEffectType.BROWSER_NAVIGATION,
            resource_requirements=ResourceRequirements(
                workload="browser_automation",
                starts_external_process=True,
            ),
            introduced_in_phase="Phase 03 (Part 3.2)",
        ),
        ToolDefinition(
            tool_id="browser.search",
            display_name="Search Web Provider",
            description="Navigate to an approved search provider ('google' or 'youtube') using literal query text (does not click results).",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop(
                    "query",
                    "string",
                    required=True,
                    min_length=1,
                    max_length=300,
                    sensitive=True,
                    description="Literal search text query.",
                ),
                _prop(
                    "provider",
                    "string",
                    description="Approved search provider ('google' or 'youtube').",
                    enum_values=("google", "youtube"),
                    max_length=16,
                ),
                _prop(
                    "browser_mode",
                    "string",
                    description="Browser mode ('managed' or 'default').",
                    enum_values=("managed", "default"),
                    max_length=16,
                ),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_search_generic,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.search",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("search", "enabled"),
                windows_only=True,
            ),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy(
                "search_destination_and_query_readback",
                "Approved provider destination and decoded query match",
            ),
            side_effect_type=ToolSideEffectType.BROWSER_NAVIGATION,
            resource_requirements=ResourceRequirements(
                workload="browser_automation",
                starts_external_process=True,
            ),
            introduced_in_phase="Phase 03 (Part 3.2)",
        ),
        ToolDefinition(
            tool_id="browser.search_status",
            display_name="Search Status and Context",
            description="Inspect registered search providers, default provider, and in-memory session search context.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop(
                    "provider",
                    "string",
                    description="Optional provider filter ('google' or 'youtube').",
                    enum_values=("google", "youtube"),
                    max_length=16,
                ),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_search_status,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("browser.search.inspect",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("SEARCH_SESSION_OBSERVATION", "Session search state reported"),
            introduced_in_phase="Phase 03 (Part 3.2)",
        ),
        ToolDefinition(
            tool_id="browser.repeat_search",
            display_name="Repeat Last Search",
            description="Explicitly re-run the last verified or accepted search from the current session.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop(
                    "provider",
                    "string",
                    description="Optional provider filter ('google' or 'youtube').",
                    enum_values=("google", "youtube"),
                    max_length=16,
                ),
                _prop(
                    "browser_mode",
                    "string",
                    description="Optional browser mode override ('managed' or 'default').",
                    enum_values=("managed", "default"),
                    max_length=16,
                ),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_repeat_search,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.search", "browser.search.repeat"),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("search", "enabled"),
                windows_only=True,
            ),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy(
                "search_destination_and_query_readback",
                "Repeated search destination and query verified",
            ),
            side_effect_type=ToolSideEffectType.BROWSER_NAVIGATION,
            introduced_in_phase="Phase 03 (Part 3.2)",
        ),
        ToolDefinition(
            tool_id="browser.clear_search_context",
            display_name="Clear Search Context",
            description="Clear in-memory session-local search history without deleting browser profiles.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_clear_search_context,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.search.inspect",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("SEARCH_SESSION_OBSERVATION", "In-memory search context cleared"),
            introduced_in_phase="Phase 03 (Part 3.2)",
        ),
        # --- Browser Media Playback Controls (Phase 03, Part 3.4) ---
        ToolDefinition(
            tool_id="browser.media_status",
            display_name="Inspect Browser Media State",
            description="Inspect HTML5/YouTube media players, playback progress, volume, and fullscreen status on a managed tab.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
                _prop("media_index", "integer", description="Optional 0-based media element index.", min_value=0, max_value=20),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_bm_simple("status"),
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("browser.media.inspect",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_media", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("BROWSER_MEDIA_STATE_VERIFICATION", "Media state snapshot observed"),
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.media_play",
            display_name="Play Browser Media",
            description="Start HTML5/YouTube media playback and verify measurable playback progress.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
                _prop("media_index", "integer", description="Optional 0-based media element index.", min_value=0, max_value=20),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_bm_simple("play", pass_cancel=True),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.media.playback",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_media", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(10.0, 20.0),
            verification_policy=VerificationPolicy("BROWSER_MEDIA_STATE_VERIFICATION", "Playback state active and time advancing"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.media_pause",
            display_name="Pause Browser Media",
            description="Pause active HTML5/YouTube media playback and verify paused state.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
                _prop("media_index", "integer", description="Optional 0-based media element index.", min_value=0, max_value=20),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_bm_simple("pause"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.media.playback",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_media", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 12.0),
            verification_policy=VerificationPolicy("BROWSER_MEDIA_STATE_VERIFICATION", "Media element observed paused"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.media_resume",
            display_name="Resume Browser Media",
            description="Resume paused browser media and verify playback progress.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
                _prop("media_index", "integer", description="Optional 0-based media element index.", min_value=0, max_value=20),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_bm_simple("resume", pass_cancel=True),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.media.playback",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_media", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(10.0, 20.0),
            verification_policy=VerificationPolicy("BROWSER_MEDIA_STATE_VERIFICATION", "Playback state active and advancing"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.media_toggle",
            display_name="Toggle Browser Media Play/Pause",
            description="Toggle browser media playback state based on live inspected player state.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
                _prop("media_index", "integer", description="Optional 0-based media element index.", min_value=0, max_value=20),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_bm_simple("toggle", pass_cancel=True),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.media.playback",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_media", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(10.0, 20.0),
            verification_policy=VerificationPolicy("BROWSER_MEDIA_STATE_VERIFICATION", "Resulting play/pause state verified"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.media_enter_fullscreen",
            display_name="Enter Player Fullscreen",
            description="Enter browser media player fullscreen using Fullscreen API / semantic player control.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
                _prop("media_index", "integer", description="Optional 0-based media element index.", min_value=0, max_value=20),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_bm_simple("enter_fullscreen"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.media.fullscreen",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_media", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 12.0),
            verification_policy=VerificationPolicy("BROWSER_MEDIA_STATE_VERIFICATION", "document.fullscreenElement verified"),
            side_effect_type=ToolSideEffectType.BROWSER_SESSION,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.media_exit_fullscreen",
            display_name="Exit Player Fullscreen",
            description="Exit browser media player fullscreen cleanly.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
                _prop("media_index", "integer", description="Optional 0-based media element index.", min_value=0, max_value=20),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_bm_simple("exit_fullscreen"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.media.fullscreen",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_media", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 12.0),
            verification_policy=VerificationPolicy("BROWSER_MEDIA_STATE_VERIFICATION", "Fullscreen cleared"),
            side_effect_type=ToolSideEffectType.BROWSER_SESSION,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.media_set_volume",
            display_name="Set Browser Player Volume",
            description="Set browser media player volume (0-100%) independently of Windows OS system volume.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("percent", "integer", required=True, description="Player volume percentage (0-100).", min_value=0, max_value=100),
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
                _prop("media_index", "integer", description="Optional 0-based media element index.", min_value=0, max_value=20),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_bm_set_volume,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.media.volume",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_media", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("BROWSER_MEDIA_STATE_VERIFICATION", "Player volume percentage verified"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.media_mute",
            display_name="Mute Browser Media",
            description="Mute browser player audio without modifying Windows system audio endpoints.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
                _prop("media_index", "integer", description="Optional 0-based media element index.", min_value=0, max_value=20),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_bm_simple("mute"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.media.volume",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_media", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("BROWSER_MEDIA_STATE_VERIFICATION", "Player muted=true verified"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.media_unmute",
            display_name="Unmute Browser Media",
            description="Unmute browser player audio without modifying Windows system audio endpoints.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
                _prop("media_index", "integer", description="Optional 0-based media element index.", min_value=0, max_value=20),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_bm_simple("unmute"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.media.volume",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_media", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("BROWSER_MEDIA_STATE_VERIFICATION", "Player muted=false verified"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.media_seek_relative",
            display_name="Seek Browser Media Relative",
            description="Seek forward or backward by bounded relative seconds within the active browser media player.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("offset_seconds", "number", required=True, description="Relative seconds (+forward / -rewind).", min_value=-36000, max_value=36000),
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
                _prop("media_index", "integer", description="Optional 0-based media element index.", min_value=0, max_value=20),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_bm_seek_relative,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.media.seek",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_media", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("BROWSER_MEDIA_STATE_VERIFICATION", "Media currentTime updated"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.media_seek_to",
            display_name="Seek Browser Media Position",
            description="Seek to a bounded absolute timestamp in seconds within the active browser media player.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("position_seconds", "number", required=True, description="Absolute position in seconds (>= 0).", min_value=0, max_value=86400),
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
                _prop("media_index", "integer", description="Optional 0-based media element index.", min_value=0, max_value=20),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_bm_seek_to,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.media.seek",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_media", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("BROWSER_MEDIA_STATE_VERIFICATION", "Media currentTime observed near target"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.media_set_speed",
            display_name="Set Browser Media Speed",
            description="Adjust browser media playback rate within configured safe bounds (0.5x-2.0x).",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("rate", "number", required=True, description="Playback rate multiplier (0.5-2.0).", min_value=0.25, max_value=4.0),
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
                _prop("media_index", "integer", description="Optional 0-based media element index.", min_value=0, max_value=20),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_bm_set_speed,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.media.speed",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_media", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("BROWSER_MEDIA_STATE_VERIFICATION", "Playback rate verified"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        # --- Browser Tabs & Navigation History (Phase 03, Part 3.4) ---
        ToolDefinition(
            tool_id="browser.tabs_list",
            display_name="List Managed Browser Tabs",
            description="Enumerate open JARVIS-managed browser tabs with stable page IDs, URLs, and titles.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_tabs_list,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("browser.tabs.inspect",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_tabs", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("BROWSER_TAB_OBSERVATION", "Managed tab inventory read"),
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.tabs_new",
            display_name="Open New Managed Tab",
            description="Open a new bounded tab inside the active JARVIS-managed browser session.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("target", "string", description="Optional safe URL, domain, or website alias to load.", max_length=2048),
                _prop("select", "boolean", default=True, description="Whether to switch focus to the newly opened tab."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_tabs_new,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.tabs.create",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_tabs", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy("BROWSER_TAB_OBSERVATION", "New managed tab registered within cap"),
            side_effect_type=ToolSideEffectType.BROWSER_SESSION,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.tabs_select",
            display_name="Select Managed Tab",
            description="Switch active focus to a managed tab identified by page_id, 1-based index, title, or host.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Stable managed page ID (e.g., P1).", max_length=24),
                _prop("index", "integer", description="1-based open tab index.", min_value=1, max_value=20),
                _prop("title", "string", description="Unique substring/exact tab title.", max_length=256),
                _prop("host", "string", description="Unique URL host (e.g., youtube.com).", max_length=256),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_tabs_select,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.tabs.select",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_tabs", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("BROWSER_TAB_OBSERVATION", "Target tab active in BrowserContext"),
            side_effect_type=ToolSideEffectType.BROWSER_SESSION,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.tabs_next",
            display_name="Select Next Tab",
            description="Switch to the next open JARVIS-managed browser tab.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_tabs_next,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.tabs.select",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_tabs", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("BROWSER_TAB_OBSERVATION", "Next tab active"),
            side_effect_type=ToolSideEffectType.BROWSER_SESSION,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.tabs_previous",
            display_name="Select Previous Tab",
            description="Switch to the previous open JARVIS-managed browser tab.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_tabs_previous,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.tabs.select",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_tabs", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("BROWSER_TAB_OBSERVATION", "Previous tab active"),
            side_effect_type=ToolSideEffectType.BROWSER_SESSION,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.tabs_close",
            display_name="Close Managed Tab",
            description="Close a specific managed tab after explicit confirmation (cannot silently close the last tab).",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Stable managed page ID.", max_length=24),
                _prop("index", "integer", description="1-based open tab index.", min_value=1, max_value=20),
                _prop("title", "string", description="Unique tab title.", max_length=256),
                _prop("host", "string", description="Unique URL host.", max_length=256),
                _prop("confirmed", "boolean", default=False, description="Direct-user confirmation flag."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_tabs_close,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("browser.tabs.close",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_tabs", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 12.0),
            verification_policy=VerificationPolicy("BROWSER_TAB_OBSERVATION", "Target tab removed from live inventory"),
            confirmation_policy=ConfirmationPolicy(always_required=False, scope="browser_tab_close"),
            side_effect_type=ToolSideEffectType.BROWSER_SESSION,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.back",
            display_name="Browser History Back",
            description="Navigate back in the active managed browser tab history with URL/redirect policy checks.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_history("back"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.history.navigate",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_tabs", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy("BROWSER_HISTORY_OBSERVATION", "URL and generation state updated"),
            side_effect_type=ToolSideEffectType.BROWSER_NAVIGATION,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.forward",
            display_name="Browser History Forward",
            description="Navigate forward in the active managed browser tab history with URL/redirect policy checks.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_history("forward"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.history.navigate",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_tabs", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy("BROWSER_HISTORY_OBSERVATION", "Forward URL verified"),
            side_effect_type=ToolSideEffectType.BROWSER_NAVIGATION,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        ToolDefinition(
            tool_id="browser.reload",
            display_name="Reload Managed Tab",
            description="Reload the current page in the active managed browser tab cleanly.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_history("reload"),
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.history.navigate",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_tabs", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy("BROWSER_HISTORY_OBSERVATION", "Page reload verified"),
            side_effect_type=ToolSideEffectType.BROWSER_NAVIGATION,
            introduced_in_phase="Phase 03 (Part 3.4)",
        ),
        # --- DOM Video Result Selection (Phase 03 Part 3.3 Prerequisite for Exit Gate) ---
        ToolDefinition(
            tool_id="browser.inspect_results",
            display_name="Inspect Search Results DOM",
            description="Extract and filter visible eligible results from supported search layouts (excluding ads/hidden/duplicates).",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
                _prop("video_only", "boolean", default=True, description="Filter strictly for video results."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_browser_inspect_results,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("browser.dom.select",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("DOM_RESULT_EXTRACTION", "Layout matched and candidates filtered"),
            introduced_in_phase="Phase 03 (Part 3.3 prereq)",
        ),
        ToolDefinition(
            tool_id="browser.open_video_result",
            display_name="Open Eligible Video Result",
            description="Select and open the Nth unambiguous eligible video result and verify destination (without guaranteed playback).",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("index", "integer", default=1, description="1-based eligible video result index.", min_value=1, max_value=20),
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_browser_open_video_result,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.dom.select", "browser.navigate"),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy("VIDEO_RESULT_SELECTION", "Destination opened and verified"),
            side_effect_type=ToolSideEffectType.BROWSER_NAVIGATION,
            introduced_in_phase="Phase 03 (Part 3.3 prereq)",
        ),
        ToolDefinition(
            tool_id="browser.play_result",
            display_name="Play Eligible Video Result",
            description="Open the Nth eligible video result, verify destination, and start/verify media playback.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("index", "integer", default=1, description="1-based eligible video result index.", min_value=1, max_value=20),
                _prop("page_id", "string", description="Optional managed tab page_id.", max_length=24),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_browser_play_result,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.dom.select", "browser.media.playback"),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_media", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy("VIDEO_RESULT_SELECTION", "Destination and playback verified independently"),
            side_effect_type=ToolSideEffectType.MEDIA_PLAYBACK,
            introduced_in_phase="Phase 03 (Part 3.4/3.5)",
        ),
        # --- Network Diagnostics & Browser Reliability (Phase 03, Part 3.5) ---
        ToolDefinition(
            tool_id="network.status",
            display_name="Local Network Status",
            description="Inspect local network interfaces and passive browser observations without making external requests.",
            category=ToolCategory.DIAGNOSTICS,
            input_schema=_schema(
                _prop("destination_host", "string", description="Optional host to match passive session reachability.", max_length=256),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_network_status,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("network.read",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("NETWORK_OBSERVATION", "Local interface state inspected"),
            introduced_in_phase="Phase 03 (Part 3.5)",
        ),
        ToolDefinition(
            tool_id="network.diagnose",
            display_name="Diagnose Approved Destination Reachability",
            description="Run a bounded, explicitly authorized DNS and TLS check for an approved provider (Google/YouTube).",
            category=ToolCategory.DIAGNOSTICS,
            input_schema=_schema(
                _prop("provider", "string", default="google", description="Approved provider ('google' or 'youtube').", enum_values=("google", "youtube"), max_length=16),
                _prop("authorized", "boolean", default=False, description="Explicit user authorization for external probe."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_network_diagnose,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("network.diagnose",),
            required_capabilities=CapabilityRequirement(
                config_flag_path=("network", "diagnostics_enabled"),
                windows_only=True,
            ),
            timeout_policy=TimeoutPolicy(10.0, 15.0),
            verification_policy=VerificationPolicy("NETWORK_OBSERVATION", "Bounded provider probe outcome observed"),
            introduced_in_phase="Phase 03 (Part 3.5)",
        ),
        ToolDefinition(
            tool_id="browser.failure_status",
            display_name="Last Browser Failure Status",
            description="Inspect the latest classified browser failure, stage, evidence, and active handover in session.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_failure_status,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("browser.inspect",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("FAILURE_STATE_OBSERVATION", "Session failure snapshot returned"),
            introduced_in_phase="Phase 03 (Part 3.5)",
        ),
        ToolDefinition(
            tool_id="browser.recovery_status",
            display_name="Browser Recovery Status",
            description="Inspect managed session liveness, pending manual handover state, and recovery guidance.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_recovery_status,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("browser.inspect",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("RECOVERY_STATE_OBSERVATION", "Recovery status inspected"),
            introduced_in_phase="Phase 03 (Part 3.5)",
        ),
        ToolDefinition(
            tool_id="browser.recovery_reinspect",
            display_name="Reinspect Current Browser Page",
            description="Explicitly recheck current page state after manual login/consent/CAPTCHA without replaying mutations.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_recovery_reinspect,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("browser.inspect",),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_reliability", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            verification_policy=VerificationPolicy("BROWSER_PAGE_REINSPECTION", "Live page state classified without replay"),
            introduced_in_phase="Phase 03 (Part 3.5)",
        ),
        ToolDefinition(
            tool_id="browser.recovery_clear_context",
            display_name="Clear Browser Recovery Context",
            description="Clear session-local failure history, handover records, and short-lived network probe cache.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_recovery_clear,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("browser.inspect",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("RECOVERY_STATE_OBSERVATION", "Reliability context cleared"),
            introduced_in_phase="Phase 03 (Part 3.5)",
        ),
        ToolDefinition(
            tool_id="browser.recovery_restart_session",
            display_name="Restart Managed Browser Session",
            description="Explicitly close JARVIS-owned browser session after confirmation and launch a fresh isolated session.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("confirmed", "boolean", default=False, description="Direct-user confirmation flag."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=_handle_recovery_restart,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("browser.launch", "browser.close"),
            required_capabilities=CapabilityRequirement(
                automation_master_required=True,
                config_flag_path=("browser_reliability", "enabled"),
                windows_only=True,
                requires_playwright=True,
            ),
            timeout_policy=TimeoutPolicy(20.0, 35.0),
            verification_policy=VerificationPolicy("BROWSER_SESSION_RESTART", "Fresh managed session started after cleanup"),
            confirmation_policy=ConfirmationPolicy(always_required=False, scope="browser_session_restart"),
            side_effect_type=ToolSideEffectType.BROWSER_SESSION,
            introduced_in_phase="Phase 03 (Part 3.5)",
        ),
        # --- Scoped File Search & Inspection (Phase 04, Part 4.1) ---
        ToolDefinition(
            tool_id="files.list_roots",
            display_name="List File Search Roots",
            description="Inspect Windows Known Folders and configured search roots along with explicit approval state.",
            category=ToolCategory.FILES,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_list_roots,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("files.roots_inspect",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("FILESYSTEM_ROOT_DISCOVERY", "Root discovery and approval statuses observed"),
            introduced_in_phase="Phase 04 (Part 4.1)",
        ),
        ToolDefinition(
            tool_id="files.find",
            display_name="Find Scoped Files & Folders",
            description="Search approved directories using bounded os.scandir traversal and filename/extension/size/date filters.",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("root", "string", description="Approved root ID or alias (Desktop, Documents, Downloads).", max_length=64),
                _prop("subpath", "string", description="Optional relative subpath within the selected approved root.", max_length=256),
                _prop("query", "string", description="Literal filename query or single-component glob.", max_length=255),
                _prop("match_mode", "string", default="contains", enum_values=("exact", "contains", "prefix", "suffix", "glob"), description="Filename matching mode."),
                _prop("extension", "string", description="Extension filter (e.g. '.pdf').", max_length=24),
                _prop("file_type", "string", description="Semantic extension group (e.g. 'pdf', 'python', 'images', 'documents').", max_length=32),
                _prop("entry_type", "string", default="any", enum_values=("file", "directory", "any"), description="Entry kind filter."),
                _prop("min_size_bytes", "integer", description="Minimum file size in bytes.", min_value=0),
                _prop("max_size_bytes", "integer", description="Maximum file size in bytes.", min_value=0),
                _prop("modified_after", "string", description="ISO date/datetime lower bound.", max_length=40),
                _prop("modified_before", "string", description="ISO date/datetime upper bound.", max_length=40),
                _prop("modified_window", "string", description="Relative window ('today', 'yesterday', 'last N days').", max_length=40),
                _prop("latest", "boolean", default=False, description="Order newest modified entries first."),
                _prop("sort_by", "string", default="relevance", enum_values=("relevance", "modified_desc", "modified_asc", "name_asc", "name_desc", "size_desc", "size_asc"), description="Deterministic result ordering."),
                _prop("max_depth", "integer", description="Override max directory depth (1..8).", min_value=0, max_value=8),
                _prop("limit", "integer", description="Maximum returned matches (1..100).", min_value=1, max_value=100),
                _prop("timeout_seconds", "number", description="Scan timeout budget (0.1..15s).", min_value=0.1, max_value=15.0),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_find,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("files.search",),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("BOUNDED_SCOPED_FILE_SEARCH", "Matches verified inside approved roots"),
            introduced_in_phase="Phase 04 (Part 4.1)",
        ),
        ToolDefinition(
            tool_id="files.list_directory",
            display_name="List Approved Directory",
            description="List direct immediate children (depth 0) inside an approved root or subpath.",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("root", "string", required=True, description="Approved root ID or alias.", min_length=1, max_length=64),
                _prop("subpath", "string", description="Optional relative subdirectory inside root.", max_length=256),
                _prop("entry_type", "string", default="any", enum_values=("file", "directory", "any"), description="Entry filter."),
                _prop("sort_by", "string", default="name_asc", enum_values=("relevance", "modified_desc", "modified_asc", "name_asc", "name_desc", "size_desc", "size_asc"), description="Sorting order."),
                _prop("limit", "integer", description="Maximum entries to return (1..100).", min_value=1, max_value=100),
                _prop("timeout_seconds", "number", description="Timeout budget (0.1..15s).", min_value=0.1, max_value=15.0),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_list_directory,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("files.directory_list",),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("BOUNDED_DIRECTORY_LISTING", "Direct directory children listed cleanly"),
            introduced_in_phase="Phase 04 (Part 4.1)",
        ),
        ToolDefinition(
            tool_id="files.get_metadata",
            display_name="Inspect File or Folder Metadata",
            description="Verify and return filesystem metadata (size, timestamps, attributes) without reading file contents.",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("index", "integer", description="1-based index from latest session search snapshot.", min_value=1, max_value=100),
                _prop("path", "string", description="Approved absolute or root-relative path.", max_length=1024),
                _prop("snapshot_id", "string", description="Optional explicit snapshot ID.", max_length=32),
                _prop("root", "string", description="Optional root hint for relative path lookup.", max_length=64),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_get_metadata,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("files.metadata_inspect",),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("FILE_METADATA_OBSERVATION", "Live non-following stat metadata observed"),
            introduced_in_phase="Phase 04 (Part 4.1)",
        ),
        ToolDefinition(
            tool_id="files.find_latest",
            display_name="Find Latest Files",
            description="Find the most recently modified files inside approved directories.",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("root", "string", description="Approved root ID or alias.", max_length=64),
                _prop("extension", "string", description="Optional extension filter (e.g. '.pdf').", max_length=24),
                _prop("file_type", "string", description="Optional semantic file type filter.", max_length=32),
                _prop("limit", "integer", default=5, description="Maximum newest files to return (1..100).", min_value=1, max_value=100),
                _prop("max_depth", "integer", description="Maximum directory depth (0..8).", min_value=0, max_value=8),
                _prop("timeout_seconds", "number", description="Timeout budget (0.1..15s).", min_value=0.1, max_value=15.0),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_find_latest,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("files.search",),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("BOUNDED_SCOPED_FILE_SEARCH", "Newest files ordered by observed mtime"),
            introduced_in_phase="Phase 04 (Part 4.1)",
        ),
        ToolDefinition(
            tool_id="files.search_status",
            display_name="File Search Session Status",
            description="Inspect approved roots summary and active session search snapshot metadata.",
            category=ToolCategory.FILES,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_search_status,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("files.roots_inspect",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("SEARCH_CONTEXT_OBSERVATION", "Session file search state inspected"),
            introduced_in_phase="Phase 04 (Part 4.1)",
        ),
        ToolDefinition(
            tool_id="files.clear_search_context",
            display_name="Clear File Search Snapshot Context",
            description="Clear temporary in-memory file search result snapshots for the current session.",
            category=ToolCategory.FILES,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_clear_search_context,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("files.context_manage",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("SEARCH_CONTEXT_OBSERVATION", "Temporary snapshots cleared"),
            introduced_in_phase="Phase 04 (Part 4.1)",
        ),
        # --- Safe File Creation & Renaming (Phase 04, Part 4.2) ---
        ToolDefinition(
            tool_id="files.create_folder",
            display_name="Create Approved Directory",
            description="Create an exclusive new directory inside an explicitly writable approved root without replacing existing entries.",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("root", "string", description="Approved writable root ID or alias.", max_length=64),
                _prop("relative_parent", "string", default="", description="Existing relative parent subdirectory inside root.", max_length=256),
                _prop("name", "string", description="Single-component new directory name.", max_length=255),
                _prop("path", "string", description="Optional approved absolute destination path (for compatibility).", max_length=1024),
                _prop("overwrite", "boolean", default=False, description="Only false is accepted in Part 4.2."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_create_folder,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("files.create_folder",),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "mutations", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("FILESYSTEM_METADATA_READBACK", "New directory observed on disk inside approved root"),
            side_effect_type=ToolSideEffectType.FILESYSTEM_MUTATION,
            introduced_in_phase="Phase 04 (Part 4.2)",
        ),
        ToolDefinition(
            tool_id="files.create_file",
            display_name="Create Empty Text File",
            description="Create an exclusive empty file inside an explicitly writable approved root using allowed extensions.",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("root", "string", description="Approved writable root ID or alias.", max_length=64),
                _prop("relative_parent", "string", default="", description="Existing relative parent subdirectory inside root.", max_length=256),
                _prop("name", "string", description="Single-component new filename.", max_length=255),
                _prop("path", "string", description="Optional approved absolute destination path.", max_length=1024),
                _prop("default_text_extension", "string", description="Optional default extension (e.g. '.txt') if requested explicitly as text file.", max_length=12),
                _prop("overwrite", "boolean", default=False, description="Only false is accepted in Part 4.2."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_create_file,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("files.create_file",),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "mutations", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("FILESYSTEM_METADATA_READBACK", "New zero-byte file observed on disk inside approved root"),
            side_effect_type=ToolSideEffectType.FILESYSTEM_MUTATION,
            introduced_in_phase="Phase 04 (Part 4.2)",
        ),
        ToolDefinition(
            tool_id="files.rename_file",
            display_name="Rename Approved File",
            description="Rename a verified file within its current parent directory using Windows no-replacement semantics.",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("root", "string", description="Approved writable root ID or alias.", max_length=64),
                _prop("source_relative_path", "string", description="Relative source path inside root.", max_length=512),
                _prop("index", "integer", description="1-based index from latest session search snapshot.", min_value=1, max_value=100),
                _prop("snapshot_id", "string", description="Optional explicit snapshot ID.", max_length=32),
                _prop("new_name", "string", required=True, description="Single-component destination filename.", min_length=1, max_length=255),
                _prop("overwrite", "boolean", default=False, description="Only false is accepted in Part 4.2."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_rename_file,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("files.rename_file",),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "mutations", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("FILESYSTEM_IDENTITY_READBACK", "Destination observed with preserved file identity"),
            confirmation_policy=ConfirmationPolicy(always_required=False, scope="file_mutation"),
            side_effect_type=ToolSideEffectType.FILESYSTEM_MUTATION,
            introduced_in_phase="Phase 04 (Part 4.2)",
        ),
        ToolDefinition(
            tool_id="files.rename_folder",
            display_name="Rename Approved Folder",
            description="Rename a verified directory within its current parent directory without merging or replacing targets.",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("root", "string", description="Approved writable root ID or alias.", max_length=64),
                _prop("source_relative_path", "string", description="Relative source directory path inside root.", max_length=512),
                _prop("index", "integer", description="1-based index from latest session search snapshot.", min_value=1, max_value=100),
                _prop("snapshot_id", "string", description="Optional explicit snapshot ID.", max_length=32),
                _prop("new_name", "string", required=True, description="Single-component destination directory name.", min_length=1, max_length=255),
                _prop("overwrite", "boolean", default=False, description="Only false is accepted in Part 4.2."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_rename_folder,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("files.rename_folder",),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "mutations", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("FILESYSTEM_IDENTITY_READBACK", "Destination directory observed with preserved identity"),
            confirmation_policy=ConfirmationPolicy(always_required=False, scope="file_mutation"),
            side_effect_type=ToolSideEffectType.FILESYSTEM_MUTATION,
            introduced_in_phase="Phase 04 (Part 4.2)",
        ),
        ToolDefinition(
            tool_id="files.inspect_mutation",
            display_name="Inspect Filesystem Mutation Preflight",
            description="Run read-only preflight validation and collision check for a proposed creation or rename.",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("operation", "string", required=True, enum_values=("create_folder", "create_file", "rename_file", "rename_folder"), description="Mutation operation."),
                _prop("root", "string", required=True, min_length=1, max_length=64, description="Target root ID."),
                _prop("name", "string", required=True, min_length=1, max_length=255, description="Target or new name."),
                _prop("relative_parent", "string", default="", max_length=256, description="Optional existing relative parent."),
                _prop("source_relative_path", "string", max_length=512, description="Source relative path for rename preflight."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_inspect_mutation,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("files.mutations_inspect",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("MUTATION_PREFLIGHT", "Read-only preflight evaluation returned"),
            introduced_in_phase="Phase 04 (Part 4.2)",
        ),
        ToolDefinition(
            tool_id="files.last_mutation",
            display_name="Inspect Last Filesystem Mutation",
            description="Return the most recent session-local MutationReceipt and undo metadata.",
            category=ToolCategory.FILES,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_last_mutation,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("files.mutations_inspect",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("MUTATION_RECEIPT_OBSERVATION", "Last session mutation receipt returned"),
            introduced_in_phase="Phase 04 (Part 4.2)",
        ),
        ToolDefinition(
            tool_id="files.mutation_capabilities",
            display_name="Filesystem Mutation Capabilities & Policy",
            description="Inspect effective filesystem write permissions, allowed extensions, collision policy, and safety boundaries.",
            category=ToolCategory.FILES,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_mutation_capabilities,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("files.mutations_inspect",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("MUTATION_POLICY_OBSERVATION", "Effective filesystem mutation policies returned"),
            introduced_in_phase="Phase 04 (Part 4.2)",
        ),
        ToolDefinition(
            tool_id="files.read_text",
            display_name="Read Plain-Text File",
            description="Safely read bounded plain-text content from an explicitly content-readable approved root with encoding & newline detection.",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("root", "string", max_length=64, description="Approved root ID or alias."),
                _prop("relative_path", "string", min_length=1, max_length=512, description="Relative path within root."),
                _prop("index", "integer", min_value=1, max_value=100, description="1-based FileSearchSnapshot index."),
                _prop("snapshot_id", "string", max_length=64, description="Optional snapshot ID."),
                _prop("encoding", "string", enum_values=("utf-8", "utf-8-sig", "utf-16-le", "utf-16-be"), description="Optional explicit encoding override."),
                _prop("max_characters", "integer", min_value=1, max_value=1048576, description="Optional character preview cap."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_read_text,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("files.content_read",),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "text", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("BOUNDED_TEXT_READ", "Bounded UTF-8/UTF-16 read verified with content version metadata"),
            introduced_in_phase="Phase 04 (Part 4.3)",
        ),
        ToolDefinition(
            tool_id="files.create_text",
            display_name="Create New Plain-Text File with Content",
            description="Atomically create a brand-new plain-text file containing literal content without overwriting existing files.",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("root", "string", required=True, min_length=1, max_length=64, description="Approved root ID."),
                _prop("name", "string", required=True, min_length=1, max_length=255, description="Validated single-component filename."),
                _prop("text", "string", required=True, max_length=65536, description="Literal plain-text content."),
                _prop("relative_parent", "string", default="", max_length=256, description="Optional existing relative parent directory."),
                _prop("encoding", "string", enum_values=("utf-8", "utf-8-sig", "utf-16-le", "utf-16-be"), description="Target text encoding."),
                _prop("overwrite", "boolean", default=False, description="Only false is accepted."),
                _prop("timeout_seconds", "number", min_value=1, max_value=30, description="Operation timeout seconds."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_create_text,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("files.create_file", "files.content_initialize"),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "text", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("ATOMIC_TEXT_HASH_READBACK", "Exclusive file creation verified via SHA-256 readback"),
            side_effect_type=ToolSideEffectType.FILESYSTEM_MUTATION,
            introduced_in_phase="Phase 04 (Part 4.3)",
        ),
        ToolDefinition(
            tool_id="files.initialize_text",
            display_name="Initialize Empty Text File",
            description="Atomically populate an existing 0-byte plain-text file (refuses non-empty files with FILE_NOT_EMPTY).",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("text", "string", required=True, max_length=65536, description="Literal initial plain-text content."),
                _prop("root", "string", max_length=64, description="Approved root ID or alias."),
                _prop("relative_path", "string", min_length=1, max_length=512, description="Relative path to 0-byte file."),
                _prop("index", "integer", min_value=1, max_value=100, description="1-based FileSearchSnapshot index."),
                _prop("snapshot_id", "string", max_length=64, description="Optional snapshot ID."),
                _prop("expected_version_id", "string", max_length=64, description="Optional content version ID check."),
                _prop("timeout_seconds", "number", min_value=1, max_value=30, description="Operation timeout seconds."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_initialize_text,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("files.content_initialize",),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "text", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("ATOMIC_TEXT_HASH_READBACK", "Empty-file initialization verified via SHA-256 readback"),
            side_effect_type=ToolSideEffectType.FILESYSTEM_MUTATION,
            introduced_in_phase="Phase 04 (Part 4.3)",
        ),
        ToolDefinition(
            tool_id="files.append_text",
            display_name="Append Text to Plain-Text File",
            description="Atomically append literal plain-text content to an existing approved text file after creating a verified backup.",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("text", "string", required=True, max_length=65536, description="Literal text to append."),
                _prop("root", "string", max_length=64, description="Approved root ID or alias."),
                _prop("relative_path", "string", min_length=1, max_length=512, description="Relative path within root."),
                _prop("index", "integer", min_value=1, max_value=100, description="1-based FileSearchSnapshot index."),
                _prop("snapshot_id", "string", max_length=64, description="Optional snapshot ID."),
                _prop("append_newline", "boolean", default=False, description="Insert newline before appended text when missing."),
                _prop("expected_version_id", "string", max_length=64, description="Optional content version ID check."),
                _prop("timeout_seconds", "number", min_value=1, max_value=30, description="Operation timeout seconds."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_append_text,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("files.content_append",),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "text", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("ATOMIC_TEXT_HASH_READBACK", "Backup verified and appended content SHA-256 confirmed"),
            side_effect_type=ToolSideEffectType.FILESYSTEM_MUTATION,
            introduced_in_phase="Phase 04 (Part 4.3)",
        ),
        ToolDefinition(
            tool_id="files.replace_text",
            display_name="Targeted Text Snippet Replacement",
            description="Atomically replace exact literal snippet occurrence(s) in an approved plain-text file with verified backup.",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("old_text", "string", required=True, min_length=1, max_length=65536, description="Exact literal text to replace."),
                _prop("new_text", "string", required=True, max_length=65536, description="Exact literal replacement text."),
                _prop("root", "string", max_length=64, description="Approved root ID or alias."),
                _prop("relative_path", "string", min_length=1, max_length=512, description="Relative path within root."),
                _prop("index", "integer", min_value=1, max_value=100, description="1-based FileSearchSnapshot index."),
                _prop("snapshot_id", "string", max_length=64, description="Optional snapshot ID."),
                _prop("occurrence", "string", default="unspecified", enum_values=("unspecified", "first", "specific_index", "all"), description="Disambiguation policy for multiple matches."),
                _prop("occurrence_index", "integer", min_value=1, max_value=500, description="1-based match index when occurrence=specific_index."),
                _prop("expected_version_id", "string", max_length=64, description="Optional content version ID check."),
                _prop("timeout_seconds", "number", min_value=1, max_value=30, description="Operation timeout seconds."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_replace_text,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("files.content_edit",),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "text", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("ATOMIC_TEXT_HASH_READBACK", "Backup verified and targeted replacement SHA-256 confirmed"),
            confirmation_policy=ConfirmationPolicy(always_required=False, scope="text_replacement"),
            side_effect_type=ToolSideEffectType.FILESYSTEM_MUTATION,
            introduced_in_phase="Phase 04 (Part 4.3)",
        ),
        ToolDefinition(
            tool_id="files.replace_content",
            display_name="Confirmed Full Content Replacement",
            description="Replace full plain-text content of an existing approved file (requires confirmation and verified backup).",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("text", "string", required=True, max_length=65536, description="Literal replacement content."),
                _prop("root", "string", max_length=64, description="Approved root ID or alias."),
                _prop("relative_path", "string", min_length=1, max_length=512, description="Relative path within root."),
                _prop("index", "integer", min_value=1, max_value=100, description="1-based FileSearchSnapshot index."),
                _prop("snapshot_id", "string", max_length=64, description="Optional snapshot ID."),
                _prop("expected_version_id", "string", max_length=64, description="Optional content version ID check."),
                _prop("timeout_seconds", "number", min_value=1, max_value=30, description="Operation timeout seconds."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_replace_content,
            risk_level=ToolRiskLevel.DISRUPTIVE,
            required_permissions=("files.content_replace",),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "text", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("ATOMIC_TEXT_HASH_READBACK", "Confirmed backup + atomic full content SHA-256 readback"),
            confirmation_policy=ConfirmationPolicy(always_required=True, scope="text_replacement"),
            side_effect_type=ToolSideEffectType.FILESYSTEM_MUTATION,
            introduced_in_phase="Phase 04 (Part 4.3)",
        ),
        ToolDefinition(
            tool_id="files.preview_edit",
            display_name="Preview Proposed Plain-Text Edit",
            description="Compute or return a bounded unified diff preview without creating backups or modifying files.",
            category=ToolCategory.FILES,
            input_schema=_schema(
                _prop("operation", "string", enum_values=("create_text", "initialize_text", "append_text", "replace_text", "replace_content"), description="Optional operation to preview."),
                _prop("root", "string", max_length=64, description="Approved root ID."),
                _prop("relative_path", "string", max_length=512, description="Target relative path."),
                _prop("name", "string", max_length=255, description="Filename for create_text preview."),
                _prop("relative_parent", "string", max_length=256, description="Parent directory for create_text preview."),
                _prop("index", "integer", min_value=1, max_value=100, description="Optional snapshot index."),
                _prop("snapshot_id", "string", max_length=64, description="Optional snapshot ID."),
                _prop("text", "string", max_length=65536, description="Proposed content."),
                _prop("old_text", "string", max_length=65536, description="Snippet for replace_text preview."),
                _prop("new_text", "string", max_length=65536, description="Replacement for replace_text preview."),
                _prop("occurrence", "string", default="unspecified", enum_values=("unspecified", "first", "specific_index", "all"), description="Match policy."),
                _prop("occurrence_index", "integer", min_value=1, max_value=500, description="1-based index."),
                _prop("append_newline", "boolean", default=False, description="Prepend newline for append preview."),
                _prop("expected_version_id", "string", max_length=64, description="Expected version ID."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_preview_edit,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("files.content_read",),
            required_capabilities=CapabilityRequirement(config_flag_path=("files", "text", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("DIFF_PREVIEW_ONLY", "Read-only bounded diff preview returned"),
            introduced_in_phase="Phase 04 (Part 4.3)",
        ),
        ToolDefinition(
            tool_id="files.last_edit",
            display_name="Inspect Last Text Edit Receipt",
            description="Return the most recent session-local TextEditReceipt and backup capacity summary.",
            category=ToolCategory.FILES,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_files_last_edit,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("files.content_read",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("TEXT_RECEIPT_OBSERVATION", "Session-local text edit receipt returned"),
            introduced_in_phase="Phase 04 (Part 4.3)",
        ),
        ToolDefinition(
            tool_id="text.type",
            display_name="Unicode GUI Text Typing",
            description="Insert Unicode (Hindi/Devanagari/English/emoji) text into an editable non-terminal, non-password GUI control using SendInput or explicit clipboard preservation.",
            category=ToolCategory.TEXT,
            input_schema=_schema(
                _prop("target", "string", required=True, min_length=1, max_length=128, description="Supported application target alias or window ID."),
                _prop("text", "string", required=True, min_length=1, max_length=2000, description="Literal Unicode text to type."),
                _prop("use_clipboard_fallback", "boolean", default=False, description="Use CF_UNICODETEXT clipboard paste when explicitly allowed."),
                _prop("allow_replace_selection", "boolean", default=False, description="Allow typing when non-empty selection exists in target."),
                _prop("allow_readback_verification", "boolean", default=False, description="Perform readback check where supported."),
                _prop("typing_delay_ms", "integer", default=10, min_value=0, max_value=250, description="Delay between UTF-16 chunks in ms."),
                _prop("timeout_seconds", "number", min_value=1, max_value=30, description="Operation timeout seconds."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_text_type,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("text.gui_insert",),
            required_capabilities=CapabilityRequirement(config_flag_path=("text_gui", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(10.0, 30.0),
            verification_policy=VerificationPolicy("SENDINPUT_UNICODE_SUBMITTED", "Focus, target eligibility, and UTF-16 submission observed (readback optional)"),
            side_effect_type=ToolSideEffectType.DESKTOP_INPUT,
            introduced_in_phase="Phase 04 (Part 4.3)",
        ),
        ToolDefinition(
            tool_id="text.inspect_target",
            display_name="Inspect GUI Typing Target Eligibility",
            description="Classify whether an open window's focused control is editable, password-masked, or a blocked terminal.",
            category=ToolCategory.TEXT,
            input_schema=_schema(
                _prop("target", "string", required=True, min_length=1, max_length=128, description="Target alias or window ID."),
                _prop("require_foreground", "boolean", default=False, description="Require target to be currently foreground."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_text_inspect_target,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("text.gui_insert",),
            required_capabilities=CapabilityRequirement(config_flag_path=("text_gui", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("GUI_TARGET_INSPECTION", "Focused GUI control classification reported"),
            introduced_in_phase="Phase 04 (Part 4.3)",
        ),
        ToolDefinition(
            tool_id="documents.open",
            display_name="Open Approved Document in Viewer",
            description="Open an approved PDF, plain-text, or markdown document via verified Windows association or approved viewer.",
            category=ToolCategory.DOCUMENTS,
            input_schema=_schema(
                _prop("root", "string", max_length=64, description="Approved root ID or alias."),
                _prop("relative_path", "string", min_length=1, max_length=512, description="Relative document path."),
                _prop("index", "integer", min_value=1, max_value=100, description="1-based FileSearchSnapshot index."),
                _prop("snapshot_id", "string", max_length=64, description="Optional snapshot ID."),
                _prop("file_id", "string", max_length=64, description="Temporary session document ID."),
                _prop("document", "string", max_length=256, description="'current' or document name."),
                _prop("viewer", "string", max_length=64, description="Optional approved viewer (e.g. chrome, edge, notepad)."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_documents_open,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("documents.open",),
            required_capabilities=CapabilityRequirement(config_flag_path=("documents", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(10.0, 30.0),
            verification_policy=VerificationPolicy("WINDOWS_DOCUMENT_ACTIVATION", "Verified viewer process/window or OS activation acceptance"),
            side_effect_type=ToolSideEffectType.DOCUMENT_OPEN,
            resource_requirements=ResourceRequirements(starts_external_process=True),
            introduced_in_phase="Phase 04 (Part 4.4)",
        ),
        ToolDefinition(
            tool_id="documents.get_metadata",
            display_name="Inspect Basic Document Metadata",
            description="Inspect OS file size, timestamps, document type, and capability flags without parsing PDF contents.",
            category=ToolCategory.DOCUMENTS,
            input_schema=_schema(
                _prop("root", "string", max_length=64, description="Approved root ID or alias."),
                _prop("relative_path", "string", min_length=1, max_length=512, description="Relative document path."),
                _prop("index", "integer", min_value=1, max_value=100, description="1-based FileSearchSnapshot index."),
                _prop("snapshot_id", "string", max_length=64, description="Optional snapshot ID."),
                _prop("file_id", "string", max_length=64, description="Temporary session document ID."),
                _prop("document", "string", max_length=256, description="'current' or document name."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_documents_get_metadata,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("documents.metadata.inspect",),
            required_capabilities=CapabilityRequirement(config_flag_path=("documents", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("DOCUMENT_METADATA_OBSERVATION", "Observed filesystem metadata & capabilities returned"),
            introduced_in_phase="Phase 04 (Part 4.4)",
        ),
        ToolDefinition(
            tool_id="documents.status",
            display_name="Document Subsystem & Context Status",
            description="Inspect active session document selection, viewer readiness, optional pypdf availability, and limits.",
            category=ToolCategory.DOCUMENTS,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_documents_status,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("documents.metadata.inspect",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("DOCUMENT_CONTEXT_OBSERVATION", "Session document context and subsystem capabilities reported"),
            introduced_in_phase="Phase 04 (Part 4.4)",
        ),
        ToolDefinition(
            tool_id="documents.inspect_viewers",
            display_name="Inspect Approved Document Viewers",
            description="Read-only discovery of installed PDF/text viewers and verified OS extension associations.",
            category=ToolCategory.DOCUMENTS,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_documents_inspect_viewers,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("documents.metadata.inspect",),
            required_capabilities=CapabilityRequirement(config_flag_path=("documents", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("VIEWER_DISCOVERY", "Approved PDF and editor viewer status reported"),
            introduced_in_phase="Phase 04 (Part 4.4)",
        ),
        ToolDefinition(
            tool_id="documents.clear_context",
            display_name="Clear Active Document Context",
            description="Clear temporary session-local selected document context.",
            category=ToolCategory.DOCUMENTS,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_documents_clear_context,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("documents.metadata.inspect",),
            required_capabilities=CapabilityRequirement(windows_only=True),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("DOCUMENT_CONTEXT_OBSERVATION", "Session document context cleared"),
            introduced_in_phase="Phase 04 (Part 4.4)",
        ),
        ToolDefinition(
            tool_id="documents.pdf_metadata",
            display_name="Inspect PDF Metadata & Encryption",
            description="Extract sanitized embedded PDF metadata, page count, and encryption status inside bounded PDF worker.",
            category=ToolCategory.DOCUMENTS,
            input_schema=_schema(
                _prop("root", "string", max_length=64, description="Approved root ID or alias."),
                _prop("relative_path", "string", min_length=1, max_length=512, description="Relative PDF path."),
                _prop("index", "integer", min_value=1, max_value=100, description="1-based FileSearchSnapshot index."),
                _prop("snapshot_id", "string", max_length=64, description="Optional snapshot ID."),
                _prop("file_id", "string", max_length=64, description="Temporary session document ID."),
                _prop("document", "string", max_length=256, description="'current' or PDF filename."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_documents_pdf_metadata,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("documents.pdf.inspect",),
            required_capabilities=CapabilityRequirement(config_flag_path=("documents", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy("BOUNDED_LOCAL_PDF_PARSER", "PDF metadata & encryption inspected offline in isolated worker"),
            introduced_in_phase="Phase 04 (Part 4.4)",
        ),
        ToolDefinition(
            tool_id="documents.pdf_page_count",
            display_name="Count PDF Pages",
            description="Determine exact parser-observed page count for an approved local PDF inside bounded worker.",
            category=ToolCategory.DOCUMENTS,
            input_schema=_schema(
                _prop("root", "string", max_length=64, description="Approved root ID or alias."),
                _prop("relative_path", "string", min_length=1, max_length=512, description="Relative PDF path."),
                _prop("index", "integer", min_value=1, max_value=100, description="1-based FileSearchSnapshot index."),
                _prop("snapshot_id", "string", max_length=64, description="Optional snapshot ID."),
                _prop("file_id", "string", max_length=64, description="Temporary session document ID."),
                _prop("document", "string", max_length=256, description="'current' or PDF filename."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_documents_pdf_page_count,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("documents.pdf.inspect",),
            required_capabilities=CapabilityRequirement(config_flag_path=("documents", "enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy("BOUNDED_LOCAL_PDF_PARSER", "PDF page count observed via isolated worker"),
            introduced_in_phase="Phase 04 (Part 4.4)",
        ),
        ToolDefinition(
            tool_id="documents.pdf_extract_text",
            display_name="Extract Bounded PDF Text Pages",
            description="Extract text from bounded 1-based PDF page(s) inside resource-limited offline worker.",
            category=ToolCategory.DOCUMENTS,
            input_schema=_schema(
                _prop("root", "string", max_length=64, description="Approved root ID or alias."),
                _prop("relative_path", "string", min_length=1, max_length=512, description="Relative PDF path."),
                _prop("index", "integer", min_value=1, max_value=100, description="1-based FileSearchSnapshot index."),
                _prop("snapshot_id", "string", max_length=64, description="Optional snapshot ID."),
                _prop("file_id", "string", max_length=64, description="Temporary session document ID."),
                _prop("document", "string", max_length=256, description="'current' or PDF filename."),
                _prop("page", "integer", min_value=1, max_value=1000, description="Single 1-based page number."),
                _prop("start_page", "integer", min_value=1, max_value=1000, description="1-based start page."),
                _prop("end_page", "integer", min_value=1, max_value=1000, description="1-based inclusive end page."),
                _prop("max_characters", "integer", min_value=1, max_value=100000, description="Maximum total returned characters."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_documents_pdf_extract_text,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("documents.pdf.extract_text",),
            required_capabilities=CapabilityRequirement(config_flag_path=("documents", "pdf", "extraction_enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy("BOUNDED_LOCAL_PDF_PARSER", "Bounded page text extracted from immutable PDF snapshot"),
            introduced_in_phase="Phase 04 (Part 4.4)",
        ),
        ToolDefinition(
            tool_id="documents.pdf_search",
            display_name="Search Text Inside PDF",
            description="Literal bounded Unicode text search returning matching page numbers and 200-char snippets.",
            category=ToolCategory.DOCUMENTS,
            input_schema=_schema(
                _prop("query", "string", required=True, min_length=1, max_length=256, description="Literal text query."),
                _prop("root", "string", max_length=64, description="Approved root ID or alias."),
                _prop("relative_path", "string", min_length=1, max_length=512, description="Relative PDF path."),
                _prop("index", "integer", min_value=1, max_value=100, description="1-based FileSearchSnapshot index."),
                _prop("snapshot_id", "string", max_length=64, description="Optional snapshot ID."),
                _prop("file_id", "string", max_length=64, description="Temporary session document ID."),
                _prop("document", "string", max_length=256, description="'current' or PDF filename."),
                _prop("start_page", "integer", min_value=1, max_value=1000, description="1-based start page."),
                _prop("end_page", "integer", min_value=1, max_value=1000, description="1-based inclusive end page."),
                _prop("case_sensitive", "boolean", default=False, description="Exact case matching."),
                _prop("whole_word", "boolean", default=False, description="Whole-word boundary matching."),
                _prop("match_limit", "integer", min_value=1, max_value=100, description="Maximum returned matches."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_documents_pdf_search,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("documents.pdf.search_text",),
            required_capabilities=CapabilityRequirement(config_flag_path=("documents", "pdf", "extraction_enabled"), windows_only=True),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy("BOUNDED_LOCAL_PDF_SEARCH", "Bounded literal match snippets observed across verified PDF pages"),
            introduced_in_phase="Phase 04 (Part 4.4)",
        ),
        # --- Reusable Desktop Workflows (Phase 04, Part 4.5) ---
        ToolDefinition(
            tool_id="workflows.list",
            display_name="List Registered Workflows",
            description="Enumerate trusted built-in and configured declarative workflows and availability status.",
            category=ToolCategory.WORKFLOWS,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_workflows_list,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("workflows.inspect",),
            required_capabilities=CapabilityRequirement(windows_only=False),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("WORKFLOW_REGISTRY_READ", "Trusted workflows enumerated cleanly"),
            introduced_in_phase="Phase 04 (Part 4.5)",
        ),
        ToolDefinition(
            tool_id="workflows.inspect",
            display_name="Inspect Workflow Definition & Prerequisites",
            description="Inspect steps, typed parameters, required permissions, and live readiness for one workflow.",
            category=ToolCategory.WORKFLOWS,
            input_schema=_schema(
                _prop("workflow_id", "string", required=True, min_length=1, max_length=64, description="Workflow ID or alias."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_workflows_inspect,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("workflows.inspect",),
            required_capabilities=CapabilityRequirement(windows_only=False),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("WORKFLOW_REGISTRY_READ", "Workflow definition and capability readiness reported"),
            introduced_in_phase="Phase 04 (Part 4.5)",
        ),
        ToolDefinition(
            tool_id="workflows.preview",
            display_name="Preview Compiled Workflow Plan & Preflight",
            description="Compile workflow parameters and run non-mutating preflight checks without launching apps or writing files.",
            category=ToolCategory.WORKFLOWS,
            input_schema=_schema(
                _prop("workflow_id", "string", required=True, min_length=1, max_length=64, description="Workflow ID or alias."),
                _prop("parameters", "object", description="Optional typed workflow parameters."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_workflows_preview,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("workflows.preview",),
            required_capabilities=CapabilityRequirement(config_flag_path=("workflows", "enabled"), windows_only=False),
            timeout_policy=TimeoutPolicy(5.0, 15.0),
            verification_policy=VerificationPolicy("WORKFLOW_PREFLIGHT", "Read-only plan and preflight checks completed"),
            introduced_in_phase="Phase 04 (Part 4.5)",
        ),
        ToolDefinition(
            tool_id="workflows.run",
            display_name="Execute Reviewed Desktop Workflow",
            description="Compile, preflight, confirm, and sequentially execute a reviewed declarative workflow through ToolExecutor.",
            category=ToolCategory.WORKFLOWS,
            input_schema=_schema(
                _prop("workflow_id", "string", required=True, min_length=1, max_length=64, description="Workflow ID or alias."),
                _prop("parameters", "object", description="Validated workflow parameters."),
                _prop("plan_id", "string", max_length=64, description="Optional previously compiled plan_id to verify plan freshness."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_workflows_run,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("workflows.run",),
            required_capabilities=CapabilityRequirement(config_flag_path=("workflows", "enabled"), windows_only=False),
            timeout_policy=TimeoutPolicy(60.0, 120.0),
            verification_policy=VerificationPolicy("SEQUENTIAL_WORKFLOW_ORCHESTRATION", "Every step executed via ToolExecutor with honest receipt"),
            side_effect_type=ToolSideEffectType.WORKFLOW_ORCHESTRATION,
            resource_requirements=ResourceRequirements(manages_own_orchestration_lock=True),
            introduced_in_phase="Phase 04 (Part 4.5)",
        ),
        ToolDefinition(
            tool_id="workflows.status",
            display_name="Inspect Workflow Execution Status",
            description="Inspect the latest or specified workflow run receipt in the current session.",
            category=ToolCategory.WORKFLOWS,
            input_schema=_schema(
                _prop("run", "string", max_length=64, default="last", description="'last' or explicit run_id."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_workflows_status,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("workflows.inspect",),
            required_capabilities=CapabilityRequirement(windows_only=False),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("WORKFLOW_RECEIPT_OBSERVATION", "Workflow receipt state returned"),
            introduced_in_phase="Phase 04 (Part 4.5)",
        ),
        ToolDefinition(
            tool_id="workflows.history",
            display_name="Session Workflow Execution History",
            description="List bounded session-local workflow execution receipts without persisting secrets.",
            category=ToolCategory.WORKFLOWS,
            input_schema=_schema(
                _prop("limit", "integer", min_value=1, max_value=50, default=10, description="Max receipts to return."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_workflows_history,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("workflows.inspect",),
            required_capabilities=CapabilityRequirement(windows_only=False),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            verification_policy=VerificationPolicy("WORKFLOW_RECEIPT_OBSERVATION", "Session workflow receipts returned"),
            introduced_in_phase="Phase 04 (Part 4.5)",
        ),
        ToolDefinition(
            tool_id="workflows.resume",
            display_name="Resume Confirmed/Paused Workflow Run",
            description="Safely resume an AWAITING_CONFIRMATION or PAUSED_FOR_USER workflow without replaying completed steps.",
            category=ToolCategory.WORKFLOWS,
            input_schema=_schema(
                _prop("run_id", "string", max_length=64, description="Optional run_id (defaults to last paused run)."),
                _prop("confirmation_reference", "string", max_length=64, description="Bound workflow confirmation token."),
                _prop("step_confirmation_reference", "string", max_length=64, description="Bound step-level tool confirmation token."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_workflows_resume,
            risk_level=ToolRiskLevel.REVERSIBLE,
            required_permissions=("workflows.resume",),
            required_capabilities=CapabilityRequirement(config_flag_path=("workflows", "enabled"), windows_only=False),
            timeout_policy=TimeoutPolicy(60.0, 120.0),
            verification_policy=VerificationPolicy("SEQUENTIAL_WORKFLOW_ORCHESTRATION", "Paused workflow resumed safely after validation"),
            side_effect_type=ToolSideEffectType.WORKFLOW_ORCHESTRATION,
            resource_requirements=ResourceRequirements(manages_own_orchestration_lock=True),
            introduced_in_phase="Phase 04 (Part 4.5)",
        ),
        ToolDefinition(
            tool_id="workflows.preview_undo",
            display_name="Preview Workflow Recovery & Undo Eligibility",
            description="Assess non-destructive undo options and manual recovery guidance from verified workflow receipts.",
            category=ToolCategory.WORKFLOWS,
            input_schema=_schema(
                _prop("run", "string", max_length=64, default="last", description="'last' or explicit run_id."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_workflows_preview_undo,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("workflows.inspect",),
            required_capabilities=CapabilityRequirement(windows_only=False),
            timeout_policy=TimeoutPolicy(3.0, 10.0),
            verification_policy=VerificationPolicy("UNDO_ELIGIBILITY_PREFLIGHT", "Read-only undo eligibility assessment completed"),
            introduced_in_phase="Phase 04 (Part 4.5)",
        ),
        ToolDefinition(
            tool_id="workflows.execute_undo",
            display_name="Execute Single Validated Compensation Step",
            description="Execute an eligible, confirmed, no-overwrite compensation action (e.g. verified rename-back) through ToolExecutor.",
            category=ToolCategory.WORKFLOWS,
            input_schema=_schema(
                _prop("undo_id", "string", required=True, min_length=1, max_length=64, description="Undo option ID or step_id from preview_undo."),
                _prop("run", "string", max_length=64, default="last", description="'last' or explicit run_id."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_workflows_execute_undo,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("workflows.undo",),
            required_capabilities=CapabilityRequirement(config_flag_path=("workflows", "enabled"), windows_only=False),
            timeout_policy=TimeoutPolicy(15.0, 30.0),
            verification_policy=VerificationPolicy("UNDO_COMPENSATION_TOOL", "Compensation tool executed cleanly with separate receipt"),
            confirmation_policy=ConfirmationPolicy(always_required=False, conditional_on="tool_target_confirmation", scope="workflow_undo"),
            side_effect_type=ToolSideEffectType.WORKFLOW_ORCHESTRATION,
            resource_requirements=ResourceRequirements(manages_own_orchestration_lock=True),
            introduced_in_phase="Phase 04 (Part 4.5)",
        ),
        ToolDefinition(
            tool_id="vision.status",
            display_name="Screen Observation Status",
            description="Inspect Part 8.1 UIA screen observation configuration and availability (read-only).",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_status_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.status",),
            required_capabilities=CapabilityRequirement(config_flag_path=None, windows_only=True),
            verification_policy=VerificationPolicy("DIAGNOSTICS_READ", "UIA status collected"),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.1)",
        ),
        ToolDefinition(
            tool_id="vision.inspect_active_window",
            display_name="Inspect Active Window (UIA)",
            description="Observe bounded UI Automation controls of the approved foreground window (read-only).",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(
                _prop("max_depth", "integer", min_value=1, max_value=8, description="Max traversal depth."),
                _prop("max_elements", "integer", min_value=1, max_value=300, description="Max retained elements."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_inspect_active_window_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("UIA_CONTROL_VIEW", "Bounded foreground UIA snapshot returned"),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.1)",
        ),
        ToolDefinition(
            tool_id="vision.list_controls",
            display_name="List Observed Controls",
            description="List controls from the current session's UIA observation snapshot (read-only).",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(
                _prop("control_type", "string", description="Optional canonical control type filter."),
                _prop("visible_only", "boolean", default=False, description="Only list controls with offscreen=false."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_list_controls_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("SESSION_SNAPSHOT", "Listed controls from session snapshot"),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.1)",
        ),
        ToolDefinition(
            tool_id="vision.inspect_control",
            display_name="Inspect Observed Control Reference",
            description="Inspect a session-bound UIA element reference (e.g., E001) with foreground revalidation.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(
                _prop("element_reference", "string", required=True, min_length=2, max_length=16, description="Session element reference."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_inspect_control_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("REFERENCE_REVALIDATION", "Session reference revalidated"),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.1)",
        ),
        ToolDefinition(
            tool_id="vision.refresh_observation",
            display_name="Refresh Active Window Observation",
            description="Capture a fresh bounded UIA observation of the approved foreground window.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_inspect_active_window_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("UIA_CONTROL_VIEW", "Fresh UIA snapshot returned"),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.1)",
        ),
        ToolDefinition(
            tool_id="vision.clear_observation_context",
            display_name="Clear Screen Observation Context",
            description="Clear session-local UIA observations and element references.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_clear_context_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.context_manage",),
            required_capabilities=CapabilityRequirement(config_flag_path=None, windows_only=True),
            verification_policy=VerificationPolicy("SESSION_CLEAR", "Session observation context cleared"),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.1)",
        ),
        ToolDefinition(
            tool_id="vision.browser_status",
            display_name="Browser Observation Status",
            description="Inspect Part 8.2 managed browser DOM observation availability and limits (read-only).",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_browser_status_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.browser_status",),
            required_capabilities=CapabilityRequirement(config_flag_path=None, windows_only=True),
            verification_policy=VerificationPolicy("DIAGNOSTICS_READ", "Browser observation status collected"),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.2)",
        ),
        ToolDefinition(
            tool_id="vision.browser_inspect_page",
            display_name="Inspect Managed Browser Page",
            description="Observe bounded DOM headings, links, and controls on the active managed Playwright page (read-only).",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("maximum_elements", "integer", min_value=1, max_value=200, description="Max retained DOM elements."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_browser_inspect_page_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.browser_observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "browser", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("BROWSER_DOM_OBSERVATION", "Bounded managed page DOM snapshot returned"),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.2)",
        ),
        ToolDefinition(
            tool_id="vision.browser_list_headings",
            display_name="List Observed Page Headings",
            description="List headings from the current session's browser observation snapshot.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_browser_list_headings_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.browser_observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "browser", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("SESSION_SNAPSHOT", "Page headings listed"),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.2)",
        ),
        ToolDefinition(
            tool_id="vision.browser_list_controls",
            display_name="List Observed Browser Controls",
            description="List controls from the current session's browser observation snapshot.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(_prop("role", "string", description="Optional BrowserControlRole filter.")),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_browser_list_role_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.browser_observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "browser", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("SESSION_SNAPSHOT", "Browser controls listed"),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.2)",
        ),
        ToolDefinition(
            tool_id="vision.browser_list_links",
            display_name="List Observed Page Links",
            description="List sanitized links from the current session's browser observation snapshot.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_browser_list_links_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.browser_observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "browser", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("SESSION_SNAPSHOT", "Page links listed"),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.2)",
        ),
        ToolDefinition(
            tool_id="vision.browser_list_results",
            display_name="List Observed Search Results",
            description="List verified Phase 03 search results attached to the current browser observation.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_browser_list_results_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.browser_observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "browser", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("SEARCH_RESULT_SNAPSHOT", "Verified search results listed"),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.2)",
        ),
        ToolDefinition(
            tool_id="vision.browser_inspect_element",
            display_name="Inspect Browser Element Reference",
            description="Inspect a session-bound browser reference (e.g., B001) with live DOM freshness verification.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(
                _prop("element_reference", "string", required=True, min_length=2, max_length=16, description="Session browser reference."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_browser_inspect_element_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.browser_observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "browser", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("BROWSER_REFERENCE_REVALIDATION", "Browser element revalidated"),
            timeout_policy=TimeoutPolicy(3.0, 6.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.2)",
        ),
        ToolDefinition(
            tool_id="vision.browser_refresh_observation",
            display_name="Refresh Browser Observation",
            description="Capture a fresh bounded DOM observation of the active managed browser page.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_browser_inspect_page_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.browser_observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "browser", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("BROWSER_DOM_OBSERVATION", "Fresh browser DOM snapshot returned"),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.2)",
        ),
        ToolDefinition(
            tool_id="vision.browser_clear_observation",
            display_name="Clear Browser Observation Context",
            description="Clear session-local browser observations and element references.",
            category=ToolCategory.BROWSER,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_browser_clear_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.browser_context_manage",),
            required_capabilities=CapabilityRequirement(config_flag_path=None, windows_only=True),
            verification_policy=VerificationPolicy("SESSION_CLEAR", "Browser observation context cleared"),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.2)",
        ),
        ToolDefinition(
            tool_id="vision.ocr_status",
            display_name="Screenshot & OCR Status",
            description="Inspect read-only screenshot capture and offline Tesseract OCR availability.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_ocr_status_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.ocr_status",),
            required_capabilities=CapabilityRequirement(config_flag_path=None, windows_only=True),
            verification_policy=VerificationPolicy("DIAGNOSTIC_PROBE", "Capture and OCR readiness inspected"),
            timeout_policy=TimeoutPolicy(3.0, 6.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.3)",
        ),
        ToolDefinition(
            tool_id="vision.ocr_inspect_active_window",
            display_name="Inspect Active Window via OCR",
            description="Capture the active non-protected foreground window in memory and extract text via offline Tesseract OCR.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(
                _prop("language", "string", required=False, default="eng+hin", description="OCR language: eng, hin, or eng+hin."),
                _prop("psm", "integer", required=False, description="Optional Tesseract PSM (0..13)."),
                _prop("preprocess_mode", "string", required=False, description="Optional preprocessing mode: original, grayscale, contrast, upscale, threshold."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_ocr_inspect_active_window_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.ocr_observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "ocr", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("TESSERACT_OCR_OBSERVATION", "Active window OCR text and bounding boxes observed"),
            timeout_policy=TimeoutPolicy(8.0, 12.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.3)",
        ),
        ToolDefinition(
            tool_id="vision.ocr_inspect_approved_region",
            display_name="Inspect Approved Region via OCR",
            description="Capture an explicitly bounded region inside the active foreground window in memory and extract text via offline Tesseract OCR.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(
                _prop("left", "integer", required=True, description="Screen X left coordinate."),
                _prop("top", "integer", required=True, description="Screen Y top coordinate."),
                _prop("right", "integer", required=True, description="Screen X right coordinate."),
                _prop("bottom", "integer", required=True, description="Screen Y bottom coordinate."),
                _prop("language", "string", required=False, default="eng+hin", description="OCR language: eng, hin, or eng+hin."),
                _prop("psm", "integer", required=False, description="Optional Tesseract PSM (0..13)."),
                _prop("preprocess_mode", "string", required=False, description="Optional preprocessing mode."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_ocr_inspect_approved_region_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.ocr_observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "ocr", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("TESSERACT_OCR_REGION", "Approved region OCR text observed"),
            timeout_policy=TimeoutPolicy(8.0, 12.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.3)",
        ),
        ToolDefinition(
            tool_id="vision.ocr_list_words",
            display_name="List OCR Words",
            description="List recognized OCR words from the current session observation.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(
                _prop("min_confidence", "number", required=False, description="Optional minimum confidence filter (0..100)."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_ocr_list_words_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.ocr_observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=None, windows_only=True),
            verification_policy=VerificationPolicy("SESSION_SNAPSHOT", "OCR words listed from session observation"),
            timeout_policy=TimeoutPolicy(3.0, 6.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.3)",
        ),
        ToolDefinition(
            tool_id="vision.ocr_list_lines",
            display_name="List OCR Lines",
            description="List grouped OCR lines from the current session observation.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_ocr_list_lines_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.ocr_observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=None, windows_only=True),
            verification_policy=VerificationPolicy("SESSION_SNAPSHOT", "OCR lines listed from session observation"),
            timeout_policy=TimeoutPolicy(3.0, 6.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.3)",
        ),
        ToolDefinition(
            tool_id="vision.ocr_inspect_reference",
            display_name="Inspect OCR Reference",
            description="Verify and inspect a session-bound OCR word or line reference (e.g., O001, OL001).",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(
                _prop("reference_id", "string", required=True, min_length=2, max_length=16, description="Session-bound OCR reference ID such as O001 or OL001."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_ocr_inspect_reference_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.ocr_observe",),
            required_capabilities=CapabilityRequirement(config_flag_path=None, windows_only=True),
            verification_policy=VerificationPolicy("OCR_REFERENCE_REVALIDATION", "OCR reference revalidated against foreground window"),
            timeout_policy=TimeoutPolicy(3.0, 6.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.3)",
        ),
        ToolDefinition(
            tool_id="vision.ocr_clear_observation",
            display_name="Clear OCR Observation Context",
            description="Clear session-local OCR observations and references from memory.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_ocr_clear_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.ocr_context_manage",),
            required_capabilities=CapabilityRequirement(config_flag_path=None, windows_only=True),
            verification_policy=VerificationPolicy("SESSION_CLEAR", "OCR observation context cleared"),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.3)",
        ),
        ToolDefinition(
            tool_id="vision.find_target",
            display_name="Find Semantic Screen Target",
            description="Discover and rank eligible UIA, browser DOM, or OCR screen targets without clicking.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(
                _prop("query", "string", required=True, min_length=1, max_length=200, description="Natural-language target query or reference (e.g., 'Save button' or 'E003')."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_find_target_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.target_find",),
            required_capabilities=CapabilityRequirement(config_flag_path=None, windows_only=True),
            verification_policy=VerificationPolicy("SEMANTIC_TARGET_DISCOVERY", "Candidates ranked and ambiguity assessed"),
            timeout_policy=TimeoutPolicy(5.0, 10.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.4)",
        ),
        ToolDefinition(
            tool_id="vision.inspect_target",
            display_name="Inspect Selected Screen Target",
            description="Inspect a session-bound target selection reference (e.g., T001).",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(
                _prop("target_reference", "string", required=True, min_length=2, max_length=16, description="Session-bound target reference ID such as T001."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_inspect_target_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.target_inspect",),
            required_capabilities=CapabilityRequirement(config_flag_path=None, windows_only=True),
            verification_policy=VerificationPolicy("TARGET_SNAPSHOT", "Selected target inspected"),
            timeout_policy=TimeoutPolicy(3.0, 6.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.4)",
        ),
        ToolDefinition(
            tool_id="vision.preview_action",
            display_name="Preview Screen Action",
            description="Preview expected effect, risk tier, and verification method for a selected target without executing.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(
                _prop("target_reference", "string", required=True, min_length=2, max_length=16, description="Session-bound target reference ID such as T001."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_preview_action_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.action_preview",),
            required_capabilities=CapabilityRequirement(config_flag_path=None, windows_only=True),
            verification_policy=VerificationPolicy("ACTION_PREVIEW", "Screen action preview generated"),
            timeout_policy=TimeoutPolicy(3.0, 6.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.4)",
        ),
        ToolDefinition(
            tool_id="vision.click_target",
            display_name="Click Verified Screen Target",
            description="Perform one authorized semantic or physical click on a freshly revalidated target.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(
                _prop("target_reference", "string", required=True, min_length=2, max_length=16, description="Session-bound target reference ID such as T001."),
                _prop("authorization_id", "string", required=False, max_length=64, description="Exact-target single-use confirmation ID."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_click_target_tool,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("vision.click_target",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("POST_ACTION_STATE_OBSERVATION", "Target revalidated, clicked once, and postcondition checked"),
            timeout_policy=TimeoutPolicy(10.0, 15.0),
            confirmation_policy=ConfirmationPolicy(always_required=True),
            introduced_in_phase="Phase 08 (Part 8.4)",
        ),
        ToolDefinition(
            tool_id="vision.activate_target",
            display_name="Activate Verified UIA Target",
            description="Perform one authorized UIA InvokePattern activation on a freshly revalidated control.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(
                _prop("target_reference", "string", required=True, min_length=2, max_length=16, description="Session-bound target reference ID such as T001."),
                _prop("authorization_id", "string", required=False, max_length=64, description="Exact-target single-use confirmation ID."),
            ),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_activate_target_tool,
            risk_level=ToolRiskLevel.CONTEXT_SENSITIVE,
            required_permissions=("vision.activate_target",),
            required_capabilities=CapabilityRequirement(config_flag_path=("screen", "enabled"), windows_only=True),
            verification_policy=VerificationPolicy("POST_ACTION_STATE_OBSERVATION", "Target revalidated, activated once, and postcondition checked"),
            timeout_policy=TimeoutPolicy(10.0, 15.0),
            confirmation_policy=ConfirmationPolicy(always_required=True),
            introduced_in_phase="Phase 08 (Part 8.4)",
        ),
        ToolDefinition(
            tool_id="vision.clear_target_context",
            display_name="Clear Screen Target Context",
            description="Clear session-bound target selections, clarifications, and authorizations.",
            category=ToolCategory.SYSTEM_INFORMATION,
            input_schema=_schema(),
            result_schema=DEFAULT_ACTION_RESULT_SCHEMA,
            handler=handle_vision_clear_target_context_tool,
            risk_level=ToolRiskLevel.READ_ONLY,
            required_permissions=("vision.target_context_manage",),
            required_capabilities=CapabilityRequirement(config_flag_path=None, windows_only=True),
            verification_policy=VerificationPolicy("SESSION_CLEAR", "Target context cleared"),
            timeout_policy=TimeoutPolicy(2.0, 5.0),
            confirmation_policy=ConfirmationPolicy(always_required=False),
            introduced_in_phase="Phase 08 (Part 8.4)",
        ),
    ]


def register_builtin_tools(registry: ToolRegistry, *, finalize: bool = True) -> ToolRegistry:
    """Register all verified built-in tools cleanly and optionally freeze registry."""
    for defn in build_builtin_tool_definitions():
        if not registry.contains(defn.tool_id):
            registry.register(defn)
    if finalize and not registry.is_finalized:
        registry.finalize()
    logging.getLogger("jarvis_lite.tools.registry").debug(
        "registered_tools=%d finalized=%s",
        len(registry.list_tools()),
        registry.is_finalized,
    )
    return registry
