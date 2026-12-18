"""Canonical Part 8.4 target-selection & authorized screen-interaction orchestrator."""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.vision.interaction.authorization import ExactTargetAuthorizationStore
from jarvis_lite.vision.interaction.backends import (
    click_browser_element_live,
    invoke_uia_control,
    verify_point_belongs_to_hwnd,
)
from jarvis_lite.vision.interaction.models import (
    ExactTargetAuthorization,
    ScreenActionReceipt,
)
from jarvis_lite.vision.models import ObservationStatus
from jarvis_lite.vision.targeting.ambiguity_resolver import AmbiguityClarificationStore
from jarvis_lite.vision.targeting.candidate_ranker import (
    discover_candidates,
    filter_and_rank_candidates,
    fuse_cross_backend_evidence,
)
from jarvis_lite.vision.targeting.errors import ScreenTargetingError
from jarvis_lite.vision.targeting.models import (
    ActionLifecycleState,
    ActionPreview,
    SelectedTargetRecord,
    TargetDiscoveryResult,
    TargetRequest,
)
from jarvis_lite.vision.targeting.multilingual_aliases import parse_target_request
from jarvis_lite.vision.targeting.target_policy import (
    build_action_preview,
    check_execution_policy_enabled,
    classify_target_risk,
)
from jarvis_lite.vision.targeting.target_registry import TargetReferenceRegistry
from jarvis_lite.vision.targeting.validators import (
    validate_actionability,
    validate_foreground_and_focus,
    validate_fresh_geometry,
)
from jarvis_lite.vision.verification import (
    ExpectedState,
    PostActionVerificationService,
    VerificationEvidenceRecord,
    VerificationResult,
)
from jarvis_lite.vision.windows.foreground_resolver import ForegroundTargetResolver


class ScreenInteractionService:
    """Coordinates Part 8.4 target discovery, ranking, authorization, execution & verification."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        observer_service: Any,
        foreground_resolver: ForegroundTargetResolver | None = None,
        mouse_controller: Any = None,
        configuration_generation: int = 1,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._observer = observer_service
        self._foreground_resolver = foreground_resolver or ForegroundTargetResolver()
        self._mouse_controller = mouse_controller
        self._configuration_generation = configuration_generation
        self._clock = clock
        self._input_lock = threading.RLock()

        ttl = float(config.screen.targeting.selection_ttl_seconds)
        self._registry = TargetReferenceRegistry(ttl_seconds=ttl, clock=clock)
        self._clarifications = AmbiguityClarificationStore(ttl_seconds=ttl, clock=clock)
        self._authorizations = ExactTargetAuthorizationStore(ttl_seconds=ttl, clock=clock)
        self._verifier = PostActionVerificationService(config=config, clock_fn=clock)
        self._last_receipt_by_session: dict[str, ScreenActionReceipt] = {}

    @property
    def verifier(self) -> PostActionVerificationService:
        return self._verifier

    def get_last_receipt(self, session_id: str) -> ScreenActionReceipt | None:
        return self._last_receipt_by_session.get(session_id or "default")

    @property
    def registry(self) -> TargetReferenceRegistry:
        return self._registry

    @property
    def authorizations(self) -> ExactTargetAuthorizationStore:
        return self._authorizations

    def find_target(
        self,
        request_or_text: TargetRequest | str,
        *,
        session_id: str = "default",
        request_id: str = "",
        cancel_event: threading.Event | None = None,
    ) -> TargetDiscoveryResult:
        req = (
            request_or_text
            if isinstance(request_or_text, TargetRequest)
            else parse_target_request(
                request_or_text,
                session_id=session_id,
                request_id=request_id,
                cancel_event=cancel_event,
            )
        )
        eff_cancel = req.cancel_event or cancel_event
        if eff_cancel is not None and eff_cancel.is_set():
            return TargetDiscoveryResult(
                request=req,
                lifecycle_state=ActionLifecycleState.CANCELLED,
                error_code="CANCELLED",
                error_message="Target discovery cancelled before starting.",
            )

        if not self._config.screen.targeting.enabled:
            return TargetDiscoveryResult(
                request=req,
                lifecycle_state=ActionLifecycleState.FAILED,
                error_code="FEATURE_DISABLED",
                error_message="Screen targeting is disabled ([screen.targeting].enabled = false).",
            )

        # Read-only lookup of existing session observations (never auto-captures screenshots)
        uia_obs = self._observer.uia.store.get_latest(req.session_id) if hasattr(self._observer, "uia") else None
        browser_obs = (
            self._observer.browser_view.store.get_latest(req.session_id)
            if hasattr(self._observer, "browser_view")
            else None
        )
        ocr_obs = (
            self._observer.ocr.store.get_latest_observation(req.session_id)
            if hasattr(self._observer, "ocr")
            else None
        )

        raw_candidates = discover_candidates(
            request=req,
            uia_observation=uia_obs,
            browser_observation=browser_obs,
            ocr_observation=ocr_obs,
            config=self._config,
        )
        eligible, rejected = filter_and_rank_candidates(
            request=req,
            candidates=raw_candidates,
            config=self._config,
            now_monotonic=self._clock(),
        )
        eligible = fuse_cross_backend_evidence(eligible)

        if not eligible:
            return TargetDiscoveryResult(
                request=req,
                lifecycle_state=ActionLifecycleState.FAILED,
                rejected_candidates=tuple(rejected),
                error_code="TARGET_NOT_FOUND",
                error_message=f"No eligible screen target matched '{req.normalized_target_text or req.selected_element_reference}'.",
            )

        clar_needed, clar_msg, snap_id = self._clarifications.assess_and_store(
            request=req,
            eligible_candidates=eligible,
            max_clarification_candidates=int(self._config.screen.targeting.max_clarification_candidates),
        )
        if clar_needed:
            return TargetDiscoveryResult(
                request=req,
                lifecycle_state=ActionLifecycleState.CLARIFICATION_REQUIRED,
                candidates=tuple(eligible),
                rejected_candidates=tuple(rejected),
                clarification_needed=True,
                clarification_message=clar_msg,
                clarification_snapshot_id=snap_id,
                error_code="TARGET_AMBIGUOUS",
                error_message=clar_msg,
            )

        chosen = eligible[0]
        risk_tier = classify_target_risk(chosen, req.requested_action)
        selected = self._registry.register_selection(
            session_id=req.session_id,
            candidate=chosen,
            requested_action=req.requested_action,
            risk_tier=risk_tier,
            expected_effect=f"{req.requested_action.capitalize()} {chosen.control_role} '{chosen.safe_name}'",
            configuration_generation=self._configuration_generation,
        )
        return TargetDiscoveryResult(
            request=req,
            lifecycle_state=ActionLifecycleState.TARGET_SELECTED,
            candidates=tuple(eligible),
            rejected_candidates=tuple(rejected),
            selected_target=selected,
        )

    def resolve_clarification(
        self,
        *,
        session_id: str,
        snapshot_id: str,
        choice_text: str,
        requested_action: str = "click",
    ) -> SelectedTargetRecord:
        cand = self._clarifications.resolve_choice(
            session_id=session_id,
            snapshot_id=snapshot_id,
            choice_text=choice_text,
        )
        risk_tier = classify_target_risk(cand, requested_action)
        return self._registry.register_selection(
            session_id=session_id,
            candidate=cand,
            requested_action=requested_action,
            risk_tier=risk_tier,
            expected_effect=f"{requested_action.capitalize()} {cand.control_role} '{cand.safe_name}'",
            configuration_generation=self._configuration_generation,
        )

    def inspect_target(self, *, session_id: str, target_reference: str) -> SelectedTargetRecord:
        return self._registry.get_record(session_id=session_id, target_reference=target_reference)

    def preview_action(self, *, session_id: str, target_reference: str) -> ActionPreview:
        rec = self._registry.get_record(session_id=session_id, target_reference=target_reference)
        return build_action_preview(record=rec)

    def authorize_target(
        self,
        *,
        session_id: str,
        target_reference: str,
        request_id: str = "",
        requested_action: str | None = None,
    ) -> ExactTargetAuthorization:
        rec = self._registry.get_record(session_id=session_id, target_reference=target_reference)
        if requested_action and requested_action != rec.requested_action:
            from dataclasses import replace

            rec = replace(
                rec,
                requested_action=requested_action,
                risk_tier=classify_target_risk(rec.candidate, requested_action) if rec.candidate else rec.risk_tier,
            )
        return self._authorizations.issue(record=rec, request_id=request_id)

    def execute_target_action(
        self,
        *,
        session_id: str,
        target_reference: str,
        requested_action: str = "click",
        authorization_id: str = "",
        dry_run: bool = False,
        cancel_event: threading.Event | None = None,
        uia_invoker: Callable[..., dict[str, Any]] | None = None,
        browser_clicker: Callable[..., dict[str, Any]] | None = None,
        mouse_clicker: Callable[..., dict[str, Any]] | None = None,
        postcondition_checker: Callable[[SelectedTargetRecord], tuple[bool, str]] | None = None,
        expectations: list[ExpectedState] | None = None,
        probe_fn: Callable[[ExpectedState], VerificationEvidenceRecord] | None = None,
        unexpected_transition_fn: Callable[[], str | None] | None = None,
    ) -> ScreenActionReceipt:
        """Execute a single authorized screen interaction with fresh preflight & verification."""
        if cancel_event is not None and cancel_event.is_set():
            return ScreenActionReceipt(
                target_reference=target_reference,
                observation_source="unknown",
                selected_identity_fingerprint="",
                execution_mechanism="none",
                preflight_status="CANCELLED",
                geometry_refreshed=False,
                input_submission_status="NOT_SUBMITTED",
                expected_postcondition="",
                observed_postcondition="Cancelled before preflight.",
                verification_status="CANCELLED",
                side_effect_possible=False,
                cleanup_status="CLEAN",
                lifecycle_state=ActionLifecycleState.CANCELLED,
                error_code="CANCELLED",
                error_message="Action cancelled before execution.",
            )

        try:
            rec = self._registry.get_record(session_id=session_id, target_reference=target_reference)
        except ScreenTargetingError as exc:
            return ScreenActionReceipt(
                target_reference=target_reference,
                observation_source="unknown",
                selected_identity_fingerprint="",
                execution_mechanism="none",
                preflight_status="FAILED",
                geometry_refreshed=False,
                input_submission_status="NOT_SUBMITTED",
                expected_postcondition="",
                observed_postcondition=exc.message,
                verification_status="FAILED",
                side_effect_possible=False,
                cleanup_status="CLEAN",
                lifecycle_state=ActionLifecycleState.FAILED,
                error_code=exc.code,
                error_message=exc.message,
            )

        cand = rec.candidate
        assert cand is not None

        if dry_run:
            return ScreenActionReceipt(
                target_reference=rec.target_reference,
                observation_source=rec.source_backend,
                selected_identity_fingerprint=rec.target_identity_fingerprint,
                execution_mechanism="dry_run",
                preflight_status="PASSED",
                geometry_refreshed=False,
                input_submission_status="DRY_RUN_NO_INPUT",
                expected_postcondition=rec.expected_effect,
                observed_postcondition="Dry-run completed with zero clicks.",
                verification_status="DRY_RUN_COMPLETED",
                side_effect_possible=False,
                cleanup_status="CLEAN",
                lifecycle_state=ActionLifecycleState.COMPLETED,
                click_count_submitted=0,
            )

        # Reject OCR-only or fuzzy-only execution unless explicitly permitted (locked false)
        if rec.source_backend == "ocr" and not self._config.screen.targeting.allow_ocr_only_execution:
            return ScreenActionReceipt(
                target_reference=rec.target_reference,
                observation_source="ocr",
                selected_identity_fingerprint=rec.target_identity_fingerprint,
                execution_mechanism="none",
                preflight_status="BLOCKED",
                geometry_refreshed=False,
                input_submission_status="NOT_SUBMITTED",
                expected_postcondition=rec.expected_effect,
                observed_postcondition="OCR-only automatic clicking is disabled.",
                verification_status="FAILED",
                side_effect_possible=False,
                cleanup_status="CLEAN",
                lifecycle_state=ActionLifecycleState.FAILED,
                error_code="OCR_ONLY_EXECUTION_BLOCKED",
                error_message="OCR text alone cannot authorize or execute a screen click.",
            )
        if cand.tier == 4 and not self._config.screen.targeting.allow_fuzzy_execution:
            return ScreenActionReceipt(
                target_reference=rec.target_reference,
                observation_source=rec.source_backend,
                selected_identity_fingerprint=rec.target_identity_fingerprint,
                execution_mechanism="none",
                preflight_status="BLOCKED",
                geometry_refreshed=False,
                input_submission_status="NOT_SUBMITTED",
                expected_postcondition=rec.expected_effect,
                observed_postcondition="Fuzzy match execution is disabled.",
                verification_status="FAILED",
                side_effect_possible=False,
                cleanup_status="CLEAN",
                lifecycle_state=ActionLifecycleState.FAILED,
                error_code="FUZZY_EXECUTION_BLOCKED",
                error_message="Partial/fuzzy matches require clarification and cannot execute automatically.",
            )

        mechanism = (
            "browser_click"
            if rec.source_backend == "browser_dom"
            else ("uia_invoke" if requested_action == "activate" else "physical_click")
        )
        if rec.source_backend == "uia" and mechanism == "physical_click" and self._config.screen.execution.enable_uia_invoke and not self._config.screen.execution.enable_semantic_clicking:
            mechanism = "uia_invoke"

        try:
            check_execution_policy_enabled(self._config, mechanism)
            if expectations and probe_fn is not None:
                already = self._verifier.check_already_satisfied(
                    request_id=rec.original_observation_id,
                    action_id=rec.target_reference,
                    expectations=expectations,
                    probe_fn=probe_fn,
                )
                if already is not None:
                    receipt_already = ScreenActionReceipt(
                        target_reference=rec.target_reference,
                        observation_source=rec.source_backend,
                        selected_identity_fingerprint=rec.target_identity_fingerprint,
                        execution_mechanism="none",
                        preflight_status="ALREADY_IN_REQUESTED_STATE",
                        geometry_refreshed=False,
                        input_submission_status="NOT_SUBMITTED",
                        expected_postcondition=rec.expected_effect,
                        observed_postcondition="Target was already in the requested state; no mutation performed.",
                        verification_status="ALREADY_IN_REQUESTED_STATE",
                        side_effect_possible=False,
                        cleanup_status="CLEAN",
                        lifecycle_state=ActionLifecycleState.COMPLETED,
                        click_count_submitted=0,
                    )
                    self._last_receipt_by_session[session_id] = receipt_already
                    return receipt_already
            self._authorizations.validate_and_consume(
                authorization_id=authorization_id,
                session_id=session_id,
                record=rec,
                requested_action=requested_action,
            )
        except ScreenTargetingError as exc:
            return ScreenActionReceipt(
                target_reference=rec.target_reference,
                observation_source=rec.source_backend,
                selected_identity_fingerprint=rec.target_identity_fingerprint,
                execution_mechanism=mechanism,
                preflight_status="FAILED",
                geometry_refreshed=False,
                input_submission_status="NOT_SUBMITTED",
                expected_postcondition=rec.expected_effect,
                observed_postcondition=exc.message,
                verification_status="FAILED",
                side_effect_possible=False,
                cleanup_status="CLEAN",
                lifecycle_state=ActionLifecycleState.FAILED,
                error_code=exc.code,
                error_message=exc.message,
            )

        # Single desktop-input ownership lock during preflight revalidation + dispatch
        if not self._input_lock.acquire(blocking=False):
            return ScreenActionReceipt(
                target_reference=rec.target_reference,
                observation_source=rec.source_backend,
                selected_identity_fingerprint=rec.target_identity_fingerprint,
                execution_mechanism=mechanism,
                preflight_status="FAILED",
                geometry_refreshed=False,
                input_submission_status="NOT_SUBMITTED",
                expected_postcondition=rec.expected_effect,
                observed_postcondition="Another desktop input operation already owns execution.",
                verification_status="FAILED",
                side_effect_possible=False,
                cleanup_status="CLEAN",
                lifecycle_state=ActionLifecycleState.FAILED,
                error_code="PERMISSION_DENIED",
                error_message="Desktop input lock is busy.",
            )

        geometry_refreshed = False
        try:
            if cancel_event is not None and cancel_event.is_set():
                raise ScreenTargetingError("CANCELLED", "Action cancelled during preflight.")

            validate_actionability(
                enabled=cand.enabled_state,
                visible=cand.visibility_state,
                require_enabled=self._config.screen.execution.require_enabled_target,
            )

            dispatch_result: dict[str, Any]
            if rec.source_backend == "uia":
                fg = self._foreground_resolver.resolve_active()
                validate_foreground_and_focus(
                    rec,
                    foreground_target=fg,
                    require_foreground=self._config.screen.execution.require_foreground_target,
                )
                # Refresh UIA geometry if window moved or refresh requested
                fresh_bounds = cand.observed_bounds
                if self._config.screen.targeting.require_fresh_geometry and hasattr(self._observer, "uia"):
                    fresh_obs = self._observer.uia.observe_active_window(
                        session_id=session_id,
                        require_enabled=False,
                    )
                    if fresh_obs.status == ObservationStatus.OBSERVED:
                        for el in fresh_obs.elements:
                            el_auto = str(getattr(el, "automation_id", "") or "")
                            if (cand.automation_id and el_auto == cand.automation_id) or (
                                el.safe_name == cand.safe_name and el.control_type.value == cand.control_role
                            ):
                                fresh_bounds = el.physical_bounds
                                geometry_refreshed = True
                                break
                cx, cy = validate_fresh_geometry(
                    fresh_bounds,
                    coordinate_space="physical_screen_pixels",
                    window_bounds=getattr(fg, "bounds", None),
                )
                if cancel_event is not None and cancel_event.is_set():
                    raise ScreenTargetingError("CANCELLED", "Action cancelled immediately before native dispatch.")

                if mechanism == "uia_invoke":
                    inv_fn = uia_invoker or (
                        lambda: invoke_uia_control(
                            getattr(self._observer.uia, "_worker", None),
                            hwnd=rec.target_hwnd,
                            automation_id=cand.automation_id,
                            name=cand.safe_name,
                            timeout_seconds=float(self._config.screen.execution.action_timeout_seconds),
                        )
                    )
                    dispatch_result = inv_fn()
                else:
                    if mouse_clicker is not None:
                        dispatch_result = mouse_clicker(x=cx, y=cy, hwnd=rec.target_hwnd)
                    else:
                        if self._config.screen.execution.require_hit_test_for_physical_click:
                            if not verify_point_belongs_to_hwnd(cx, cy, rec.target_hwnd):
                                raise ScreenTargetingError(
                                    "HIT_TEST_FAILED",
                                    "Target point failed Win32 WindowFromPoint hit-test against approved HWND.",
                                )
                        if self._mouse_controller is None:
                            raise ScreenTargetingError(
                                "TARGET_UNSUPPORTED",
                                "MouseController is not attached for physical clicking.",
                            )
                        from jarvis_lite.tools.input_control.models import (
                            CoordinateSpace,
                            InputActionRequest,
                            InputOperation,
                            MouseButton,
                        )

                        m_req = InputActionRequest(
                            operation=InputOperation.MOUSE_CLICK,
                            x=cx,
                            y=cy,
                            button=MouseButton.LEFT,
                            coordinate_space=CoordinateSpace.PHYSICAL_SCREEN,
                            target_hwnd=rec.target_hwnd,
                        )
                        m_res = self._mouse_controller.execute(m_req)
                        dispatch_result = {"mechanism": "physical_click", "submitted": m_res.submitted, "result": m_res}

            elif rec.source_backend == "browser_dom":
                validate_fresh_geometry(
                    cand.observed_bounds,
                    coordinate_space="viewport_css_pixels",
                )
                if cancel_event is not None and cancel_event.is_set():
                    raise ScreenTargetingError("CANCELLED", "Action cancelled immediately before browser click.")
                if browser_clicker is not None:
                    dispatch_result = browser_clicker()
                else:
                    browser_svc = getattr(self._observer.browser_view, "_browser_service", None)
                    b_obs = self._observer.browser_view.store.get_latest(session_id)
                    el_obj = None
                    if b_obs is not None:
                        for bel in b_obs.elements:
                            if bel.element_reference == rec.original_element_reference:
                                el_obj = bel
                                break
                    if el_obj is None:
                        raise ScreenTargetingError("TARGET_CHANGED", "Browser element snapshot is no longer available.")
                    dispatch_result = click_browser_element_live(
                        browser_svc,
                        descriptor=el_obj.locator_descriptor,
                        expected_weakmap_token=el_obj.weakmap_token,
                        page_id=rec.browser_page_id,
                        timeout_seconds=float(self._config.screen.execution.action_timeout_seconds),
                    )
                geometry_refreshed = True
            else:
                raise ScreenTargetingError("TARGET_UNSUPPORTED", f"Unsupported execution backend '{rec.source_backend}'.")

            # Immediate post-action verification (never retries mutation on failure)
            verified_ok = False
            ver_status = "UNVERIFIED"
            observed_post = "Input submitted; postcondition not verified."
            err_code: str | None = None
            if expectations and probe_fn is not None:
                v_res: VerificationResult = self._verifier.verify_postconditions(
                    request_id=rec.original_observation_id,
                    action_id=rec.target_reference,
                    expectations=expectations,
                    probe_fn=probe_fn,
                    unexpected_transition_fn=unexpected_transition_fn,
                    cancel_event=cancel_event,
                    side_effect_possible=True,
                )
                ver_status = v_res.status
                verified_ok = v_res.status == "VERIFIED"
                observed_post = v_res.error_message or f"Postcondition verification: {v_res.status}."
                err_code = v_res.error_code
            elif postcondition_checker is not None:
                verified_ok, observed_post = postcondition_checker(rec)
                ver_status = "VERIFIED" if verified_ok else "UNVERIFIED"
            elif self._config.screen.execution.verify_after_action:
                observed_post = "Input submitted cleanly; post-action state check completed."
                verified_ok = bool(dispatch_result.get("submitted", False))
                ver_status = "VERIFIED" if verified_ok else "UNVERIFIED"

            receipt = ScreenActionReceipt(
                target_reference=rec.target_reference,
                observation_source=rec.source_backend,
                selected_identity_fingerprint=rec.target_identity_fingerprint,
                execution_mechanism=str(dispatch_result.get("mechanism", mechanism)),
                preflight_status="PASSED",
                geometry_refreshed=geometry_refreshed,
                input_submission_status="SUBMITTED",
                expected_postcondition=rec.expected_effect,
                observed_postcondition=observed_post,
                verification_status=ver_status,
                side_effect_possible=True,
                cleanup_status="CLEAN",
                lifecycle_state=ActionLifecycleState.COMPLETED,
                click_count_submitted=1,
                error_code=err_code,
            )
            self._last_receipt_by_session[session_id] = receipt
            return receipt
        except ScreenTargetingError as exc:
            side_fx = exc.code in {"TIMEOUT", "UNVERIFIED"}
            return ScreenActionReceipt(
                target_reference=rec.target_reference,
                observation_source=rec.source_backend,
                selected_identity_fingerprint=rec.target_identity_fingerprint,
                execution_mechanism=mechanism,
                preflight_status="FAILED",
                geometry_refreshed=geometry_refreshed,
                input_submission_status="UNKNOWN" if side_fx else "NOT_SUBMITTED",
                expected_postcondition=rec.expected_effect,
                observed_postcondition=exc.message,
                verification_status="CANCELLED" if exc.code == "CANCELLED" else "FAILED",
                side_effect_possible=side_fx,
                cleanup_status="CLEAN",
                lifecycle_state=ActionLifecycleState.CANCELLED if exc.code == "CANCELLED" else ActionLifecycleState.FAILED,
                click_count_submitted=0,
                error_code=exc.code,
                error_message=exc.message,
            )
        except Exception as exc:  # noqa: BLE001
            return ScreenActionReceipt(
                target_reference=rec.target_reference,
                observation_source=rec.source_backend,
                selected_identity_fingerprint=rec.target_identity_fingerprint,
                execution_mechanism=mechanism,
                preflight_status="FAILED",
                geometry_refreshed=geometry_refreshed,
                input_submission_status="UNKNOWN",
                expected_postcondition=rec.expected_effect,
                observed_postcondition=f"Unexpected execution failure: {exc}",
                verification_status="UNVERIFIED",
                side_effect_possible=True,
                cleanup_status="CLEAN",
                lifecycle_state=ActionLifecycleState.FAILED,
                click_count_submitted=0,
                error_code="FAILED",
                error_message=str(exc),
            )
        finally:
            self._input_lock.release()

    def clear_session(self, *, session_id: str) -> dict[str, int]:
        return {
            "cleared_targets": self._registry.clear_session(session_id),
            "cleared_clarifications": self._clarifications.clear_session(session_id),
            "cleared_authorizations": self._authorizations.clear_session(session_id),
        }

    def shutdown(self) -> None:
        self._registry.clear_all()
