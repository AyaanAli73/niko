"""Session-local reliability coordinator: last failure tracking, page reinspection, and authorized restart."""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, Any

from jarvis_lite.tools.browser_control.models import (
    BrowserNavigationStatus,
    BrowserSessionStatus,
)
from jarvis_lite.tools.browser_control.reliability.connectivity_probe import (
    NetworkDiagnosticsService,
)
from jarvis_lite.tools.browser_control.reliability.handover import ManualHandoverManager
from jarvis_lite.tools.browser_control.reliability.models import (
    BrowserFailure,
    PageStateClassification,
    RecoveryDecision,
)
from jarvis_lite.tools.browser_control.reliability.page_state_classifier import (
    classify_page_state,
)

if TYPE_CHECKING:
    from jarvis_lite.tools.browser import BrowserToolService


class BrowserReliabilityCoordinator:
    """In-memory coordinator tracking failures, handovers, and safe recovery actions."""

    def __init__(
        self,
        *,
        network_diagnostics: NetworkDiagnosticsService | None = None,
        handover_manager: ManualHandoverManager | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self.network = network_diagnostics or NetworkDiagnosticsService()
        self.handovers = handover_manager or ManualHandoverManager()
        self._logger = logger or logging.getLogger("jarvis_lite.browser.reliability")
        self._last_failure: BrowserFailure | None = None
        self._last_recovery: RecoveryDecision | None = None

    def record_failure(
        self,
        failure: BrowserFailure,
        recovery: RecoveryDecision | None = None,
        *,
        session_id: str | None = None,
        page_id: str | None = None,
        navigation_generation: int = 0,
        handover_expiry_seconds: int = 300,
    ) -> None:
        with self._lock:
            self._last_failure = failure
            self._last_recovery = recovery
            if failure.requires_user_attention:
                self.handovers.create_handover(
                    session_id=session_id,
                    page_id=page_id,
                    navigation_generation=navigation_generation,
                    original_request_id=failure.request_id,
                    reason_code=failure.error_code,
                    safe_message=failure.safe_message,
                    expiry_seconds=handover_expiry_seconds,
                )

    def get_failure_status(self) -> dict[str, Any]:
        with self._lock:
            lf = self._last_failure
            lr = self._last_recovery
            ho = self.handovers.current()
            if lf is None:
                return {
                    "has_failure": False,
                    "last_failure": None,
                    "last_recovery": None,
                    "active_handover": ho.to_dict() if ho else None,
                    "message": "No browser failures recorded in this session.",
                }
            return {
                "has_failure": True,
                "last_failure": lf.to_dict(),
                "last_recovery": lr.to_dict() if lr else None,
                "active_handover": ho.to_dict() if ho else None,
                "message": f"Last browser failure: {lf.error_code} ({lf.category.value}) at stage {lf.operation_stage.value}.",
            }

    def get_recovery_status(self, browser_service: BrowserToolService) -> dict[str, Any]:
        snap = browser_service.status()
        with self._lock:
            ho = self.handovers.current(session_id=snap.session_id, page_id=snap.active_page_id)
            return {
                "session_id": snap.session_id,
                "session_status": snap.status.value,
                "active_page_id": snap.active_page_id,
                "page_count": snap.page_count,
                "last_failure": self._last_failure.to_dict() if self._last_failure else None,
                "last_recovery": self._last_recovery.to_dict() if self._last_recovery else None,
                "handover": ho.to_dict() if ho else None,
                "mutation_replay_blocked": True,
                "message": (
                    f"Session={snap.status.value}, handover={ho.state.value if ho else 'NONE'}."
                ),
            }

    def clear_context(self) -> dict[str, Any]:
        with self._lock:
            self._last_failure = None
            self._last_recovery = None
            self.handovers.invalidate_for_session(None)
            self.network.clear_cache()
        return {
            "cleared": True,
            "message": "Cleared session-local browser failure, handover, and diagnostic cache context.",
        }

    def reinspect_current_page(
        self,
        browser_service: BrowserToolService,
        *,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Revalidate session/page identity and classify current page without replaying any mutation."""
        snap = browser_service.status()
        if dry_run:
            return {
                "status": "DRY_RUN",
                "session_id": snap.session_id,
                "session_status": snap.status.value,
                "page_id": snap.active_page_id,
                "replayed_previous_mutation": False,
                "message": "Dry-run: would reinspect active managed browser session & page state.",
            }
        if snap.status != BrowserSessionStatus.RUNNING:
            self.handovers.invalidate_for_session(snap.session_id)
            return {
                "status": "FAILED",
                "error_code": "BROWSER_DISCONNECTED",
                "session_id": snap.session_id,
                "session_status": snap.status.value,
                "replayed_previous_mutation": False,
                "message": "Managed browser session is not running; start or restart session explicitly.",
            }

        page_info = browser_service.get_page_info()
        landmarks: dict[str, Any] = {}
        backend = browser_service._sessions.get_active_backend()
        if backend is not None and hasattr(backend, "inspect_page_landmarks"):
            try:
                landmarks = backend.inspect_page_landmarks()
            except Exception:  # noqa: BLE001
                landmarks = {}

        page_state = classify_page_state(
            url=page_info.url,
            title=page_info.title,
            http_status=page_info.http_status,
            landmarks=landmarks,
        )
        ho = self.handovers.resolve_for_reinspection(session_id=snap.session_id)
        if page_state in {
            PageStateClassification.LOGIN_REQUIRED,
            PageStateClassification.CONSENT_REQUIRED,
            PageStateClassification.CAPTCHA_OR_CHALLENGE,
        }:
            return {
                "status": "USER_ATTENTION_REQUIRED",
                "error_code": page_state.value,
                "session_id": snap.session_id,
                "page_id": page_info.page_id,
                "url": page_info.url,
                "title": page_info.title,
                "page_state": page_state.value,
                "handover": ho.to_dict() if ho else None,
                "replayed_previous_mutation": False,
                "message": f"Current page still shows {page_state.value}; complete it manually first.",
            }

        return {
            "status": "SUCCESS",
            "session_id": snap.session_id,
            "page_id": page_info.page_id,
            "url": page_info.url,
            "title": page_info.title,
            "http_status": page_info.http_status,
            "page_state": page_state.value,
            "handover": ho.to_dict() if ho else None,
            "replayed_previous_mutation": False,
            "message": f"Reinspected page {page_info.page_id}: state={page_state.value} (no prior mutation replayed).",
        }

    def restart_managed_session(
        self,
        browser_service: BrowserToolService,
        *,
        confirmed: bool = False,
        dry_run: bool = False,
        cancellation_token: Any = None,
    ) -> dict[str, Any]:
        """Explicitly close JARVIS-owned session and start a clean managed browser after confirmation."""
        snap = browser_service.status()
        if dry_run:
            return {
                "status": "DRY_RUN",
                "previous_session_id": snap.session_id,
                "active_tabs": snap.page_count,
                "message": "Dry-run: would close JARVIS-owned managed browser and launch a fresh isolated session.",
            }
        if not confirmed:
            return {
                "status": "CONFIRMATION_REQUIRED",
                "error_code": "CONFIRMATION_REQUIRED",
                "previous_session_id": snap.session_id,
                "active_tabs": snap.page_count,
                "message": (
                    f"Confirm restarting JARVIS-managed browser session "
                    f"(active tabs={snap.page_count} will close; personal browser sessions untouched)."
                ),
            }
        if hasattr(cancellation_token, "is_set") and cancellation_token.is_set():
            return {
                "status": "CANCELLED",
                "error_code": "CANCELLED",
                "message": "Browser session restart cancelled before execution.",
            }

        self.handovers.invalidate_for_session(snap.session_id)
        close_res = browser_service.close()
        if close_res.status != BrowserNavigationStatus.SUCCESS:
            return {
                "status": "FAILED",
                "error_code": close_res.error_code or "BROWSER_CLEANUP_FAILED",
                "message": f"Previous session cleanup failed before restart: {close_res.message}",
            }
        launch_res = browser_service.launch(cancellation_token=cancellation_token)
        return {
            "status": "SUCCESS" if launch_res.status == BrowserNavigationStatus.SUCCESS else "FAILED",
            "error_code": launch_res.error_code,
            "previous_session_id": snap.session_id,
            "new_session_id": launch_res.session_id,
            "browser_pid": launch_res.browser_pid,
            "restored_previous_pages": False,
            "message": (
                f"Restarted fresh JARVIS-managed session '{launch_res.session_id}' cleanly."
                if launch_res.status == BrowserNavigationStatus.SUCCESS
                else launch_res.message
            ),
        }
