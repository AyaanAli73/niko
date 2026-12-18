"""Optional Windows media session inspection and transport controller."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from jarvis_lite.tools.system_control.models import (
    MediaSessionInfo,
    SystemControlOperation,
    SystemControlRequest,
    SystemControlResult,
    SystemControlStatus,
    SystemVerificationLevel,
)
from jarvis_lite.tools.windows_native.media_backend import (
    MediaBackendProtocol,
    RawMediaSession,
)


def _to_media_info(raw: RawMediaSession) -> MediaSessionInfo:
    return MediaSessionInfo(
        session_id=raw.session_id,
        app_id=raw.app_id,
        display_name=raw.display_name,
        playback_status=raw.playback_status,
        supports_play=raw.supports_play,
        supports_pause=raw.supports_pause,
        supports_next=raw.supports_next,
        supports_previous=raw.supports_previous,
    )


class MediaController:
    """Target-safe, privacy-filtering optional media controller."""

    def __init__(
        self,
        backend: MediaBackendProtocol,
        *,
        clock_fn: Callable[[], float] = time.monotonic,
        logger: logging.Logger | None = None,
    ) -> None:
        self._backend = backend
        self._clock = clock_fn
        self._logger = logger or logging.getLogger("jarvis_lite.tools.media")

    def execute(
        self,
        request: SystemControlRequest,
        *,
        automation_enabled: bool = True,
        system_controls_enabled: bool = True,
        media_enabled: bool = False,
        allow_global_media_key_fallback: bool = False,
        require_target_when_ambiguous: bool = True,
    ) -> SystemControlResult:
        t0 = self._clock()

        def _ms() -> float:
            return round((self._clock() - t0) * 1000.0, 2)

        if request.cancellation_token is not None and request.cancellation_token.is_set():
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.CANCELLED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="CANCELLED",
                safe_message="Media operation cancelled before execution.",
            )

        if not (automation_enabled and system_controls_enabled and media_enabled):
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.FEATURE_DISABLED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="FEATURE_DISABLED",
                safe_message="Optional media session controls are disabled in configuration.",
            )

        native_ok = self._backend.is_native_session_api_available()
        sessions = [_to_media_info(s) for s in self._backend.list_sessions()] if native_ok else []

        if request.operation == SystemControlOperation.MEDIA_STATUS:
            if not native_ok:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=None,
                    status=SystemControlStatus.UNSUPPORTED_OPERATION,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    duration_ms=_ms(),
                    error_code="MEDIA_API_UNAVAILABLE",
                    safe_message="Windows media session API (WinRT SMTC) is unavailable without optional WinRT bindings.",
                )
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=sessions[0].display_name if len(sessions) == 1 else None,
                status=SystemControlStatus.SUCCESS_VERIFIED,
                verification_level=SystemVerificationLevel.STATE_READBACK_VERIFIED,
                duration_ms=_ms(),
                details={"sessions": [s.to_dict() for s in sessions], "count": len(sessions)},
                safe_message=(
                    f"Active media sessions: {len(sessions)}."
                    if sessions
                    else "Koi active media session nahi chal raha hai."
                ),
            )

        action_map = {
            SystemControlOperation.MEDIA_PLAY: "play",
            SystemControlOperation.MEDIA_PAUSE: "pause",
            SystemControlOperation.MEDIA_NEXT: "next",
            SystemControlOperation.MEDIA_PREVIOUS: "previous",
        }
        action = action_map.get(request.operation)
        if action is None:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.UNSUPPORTED_OPERATION,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="UNSUPPORTED_OPERATION",
                safe_message=f"Unsupported media operation '{request.operation}'.",
            )

        if native_ok:
            if not sessions:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=request.target_device,
                    status=SystemControlStatus.DEVICE_NOT_FOUND,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    duration_ms=_ms(),
                    error_code="NO_MEDIA_SESSION",
                    safe_message="No active supported media session found.",
                )

            selected: MediaSessionInfo | None = None
            if request.target_device:
                needle = request.target_device.strip().lower()
                matches = [
                    s
                    for s in sessions
                    if needle in s.app_id.lower() or needle in s.display_name.lower() or s.session_id == request.target_device
                ]
                if not matches:
                    return SystemControlResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        target_reference=request.target_device,
                        status=SystemControlStatus.DEVICE_NOT_FOUND,
                        verification_level=SystemVerificationLevel.NOT_EXECUTED,
                        duration_ms=_ms(),
                        error_code="MEDIA_TARGET_NOT_FOUND",
                        safe_message=f"No active media session matched '{request.target_device}'.",
                    )
                if len(matches) > 1:
                    return SystemControlResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        target_reference=request.target_device,
                        status=SystemControlStatus.INVALID_ARGUMENT,
                        verification_level=SystemVerificationLevel.NOT_EXECUTED,
                        duration_ms=_ms(),
                        error_code="AMBIGUOUS_MEDIA_SESSION",
                        safe_message="Multiple matching media sessions active; select one explicitly.",
                    )
                selected = matches[0]
            else:
                if len(sessions) > 1 and require_target_when_ambiguous:
                    return SystemControlResult(
                        request_id=request.request_id,
                        operation=request.operation,
                        target_reference=None,
                        status=SystemControlStatus.INVALID_ARGUMENT,
                        verification_level=SystemVerificationLevel.NOT_EXECUTED,
                        duration_ms=_ms(),
                        error_code="AMBIGUOUS_MEDIA_SESSION",
                        safe_message="Multiple media sessions are active (e.g. Spotify/Chrome); specify the app target.",
                    )
                selected = sessions[0]

            cap_ok = {
                "play": selected.supports_play,
                "pause": selected.supports_pause,
                "next": selected.supports_next,
                "previous": selected.supports_previous,
            }[action]
            if not cap_ok:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=selected.display_name,
                    status=SystemControlStatus.UNSUPPORTED_OPERATION,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    duration_ms=_ms(),
                    error_code="MEDIA_ACTION_UNSUPPORTED",
                    safe_message=f"Session '{selected.display_name}' does not support '{action}'.",
                )

            if request.dry_run:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=selected.display_name,
                    status=SystemControlStatus.DRY_RUN_COMPLETED,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    duration_ms=_ms(),
                    safe_message=f"Dry-run: would send '{action}' to media session '{selected.display_name}'.",
                )

            accepted, msg, observed_state = self._backend.control_session(selected.session_id, action)
            if not accepted:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=selected.display_name,
                    status=SystemControlStatus.DEVICE_UNAVAILABLE,
                    verification_level=SystemVerificationLevel.NOT_EXECUTED,
                    duration_ms=_ms(),
                    error_code="MEDIA_SESSION_UNAVAILABLE",
                    safe_message=msg,
                )

            expected_state = {"play": "PLAYING", "pause": "PAUSED"}.get(action)
            if expected_state and observed_state == expected_state:
                return SystemControlResult(
                    request_id=request.request_id,
                    operation=request.operation,
                    target_reference=selected.display_name,
                    status=SystemControlStatus.SUCCESS_VERIFIED,
                    verification_level=SystemVerificationLevel.STATE_READBACK_VERIFIED,
                    observed_value_after=observed_state,
                    side_effect_possible=True,
                    duration_ms=_ms(),
                    safe_message=f"Media session '{selected.display_name}' is now {observed_state.lower()}.",
                )

            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=selected.display_name,
                status=SystemControlStatus.ACTION_REQUESTED_UNVERIFIED,
                verification_level=SystemVerificationLevel.REQUEST_ACCEPTED,
                observed_value_after=observed_state,
                side_effect_possible=True,
                duration_ms=_ms(),
                safe_message=f"Sir, {action} request bhej di hai, lekin playback state verify nahi kar paya.",
            )

        # Native SMTC unavailable: never claim per-app control via global fallback!
        if request.target_device:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=request.target_device,
                status=SystemControlStatus.UNSUPPORTED_OPERATION,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="MEDIA_TARGET_UNSUPPORTED",
                safe_message=(
                    f"Application-specific media control for '{request.target_device}' requires Windows SMTC "
                    "bindings and cannot use a global media key fallback."
                ),
            )

        if not allow_global_media_key_fallback:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference=None,
                status=SystemControlStatus.UNSUPPORTED_OPERATION,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="MEDIA_API_UNAVAILABLE",
                safe_message="Windows media session API is unavailable and global media-key fallback is disabled.",
            )

        # Explicit play/pause via toggle-only global key is ambiguous without state; restrict to next/previous unless explicitly requested
        fallback_key_map = {"next": "next", "previous": "previous"}
        if action not in fallback_key_map:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference="global_media_key",
                status=SystemControlStatus.UNSUPPORTED_OPERATION,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                error_code="AMBIGUOUS_GLOBAL_PLAY_PAUSE",
                safe_message="Global Play/Pause key cannot guarantee explicit Play vs Pause without session state.",
            )

        if request.dry_run:
            return SystemControlResult(
                request_id=request.request_id,
                operation=request.operation,
                target_reference="global_media_key",
                status=SystemControlStatus.DRY_RUN_COMPLETED,
                verification_level=SystemVerificationLevel.NOT_EXECUTED,
                duration_ms=_ms(),
                safe_message=f"Dry-run: would send global '{action}' media key (OS determines target app).",
            )

        ok, msg = self._backend.send_global_media_key(fallback_key_map[action])
        self._logger.info("operation=%s mode=global_fallback ok=%s", request.operation.value, ok)
        return SystemControlResult(
            request_id=request.request_id,
            operation=request.operation,
            target_reference="global_media_key",
            status=SystemControlStatus.ACTION_REQUESTED_UNVERIFIED if ok else SystemControlStatus.FAILED,
            verification_level=SystemVerificationLevel.REQUEST_ACCEPTED if ok else SystemVerificationLevel.NOT_EXECUTED,
            side_effect_possible=ok,
            duration_ms=_ms(),
            warnings=["Windows chooses the active media receiver for global media keys."] if ok else [],
            error_code=None if ok else "MEDIA_KEY_FAILED",
            safe_message=msg,
        )
