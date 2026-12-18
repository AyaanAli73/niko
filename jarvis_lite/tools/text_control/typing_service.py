"""Coordinated GUI Unicode insertion and clipboard-fallback service (Phase 04 Part 4.3)."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from jarvis_lite.config.schema import TextGuiConfig
from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.text_control.clipboard_transaction import (
    execute_clipboard_paste_transaction,
)
from jarvis_lite.tools.text_control.models import (
    GuiTargetInspection,
    GuiTextOutcome,
    GuiTypingResult,
)
from jarvis_lite.tools.text_control.target_guard import GuiTextTargetGuard
from jarvis_lite.tools.text_control.unicode_insertion import (
    prepare_unicode_lines,
    submit_unicode_batches,
)
from jarvis_lite.tools.text_control.verification import verify_gui_insertion

_GUI_TEXT_LOGGER = logging.getLogger("jarvis_lite.text.gui")


class GuiTypingService:
    """Serialized GUI text-insertion orchestrator reusing InputTargetGuard & SendInput."""

    def __init__(
        self,
        *,
        config: TextGuiConfig,
        target_guard: GuiTextTargetGuard | None = None,
        send_unicode_fn: Any = None,
        send_vk_fn: Any = None,
        clipboard_adapter: Any = None,
        readback_fn: Callable[[], str | None] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._config = config
        self._guard = target_guard or GuiTextTargetGuard()
        self._send_unicode_fn = send_unicode_fn
        self._send_vk_fn = send_vk_fn
        self._clipboard_adapter = clipboard_adapter
        self._readback_fn = readback_fn
        self._sleep_fn = sleep_fn
        self._lock = threading.Lock()

    def inspect_target(self, *, target: str, require_foreground: bool = False) -> GuiTargetInspection:
        if not self._config.enabled:
            raise TextControlError("TEXT_FEATURE_DISABLED", "GUI text typing '[text.gui].enabled' is disabled.")
        _, inspection = self._guard.validate_and_inspect(
            target=target,
            require_foreground=require_foreground,
            require_verified_application=self._config.require_verified_application,
            require_verified_editable_control=self._config.require_verified_editable_control,
            allow_terminal_typing=self._config.allow_terminal_typing,
            allow_sensitive_field_typing=self._config.allow_sensitive_field_typing,
            allow_replace_selection=True,
        )
        return inspection

    def type_text(
        self,
        *,
        target: str,
        text: str,
        use_clipboard_fallback: bool = False,
        allow_replace_selection: bool = False,
        allow_readback_verification: bool = False,
        dry_run: bool = False,
        cancel_token: Any = None,
        timeout_seconds: float | None = None,
        typing_delay_ms: int = 10,
    ) -> GuiTypingResult:
        if not self._config.enabled:
            raise TextControlError("TEXT_FEATURE_DISABLED", "GUI text typing '[text.gui].enabled' is disabled.")

        if use_clipboard_fallback and not self._config.allow_clipboard_fallback:
            raise TextControlError(
                "CLIPBOARD_PRESERVATION_UNSUPPORTED",
                "Clipboard fallback is disabled by policy ('[text.gui].allow_clipboard_fallback = false').",
            )

        with self._lock:
            lines = prepare_unicode_lines(
                text,
                max_characters=self._config.max_characters,
                allow_multiline=True,
            )
            win, inspection = self._guard.validate_and_inspect(
                target=target,
                require_foreground=not dry_run,
                require_verified_application=self._config.require_verified_application,
                require_verified_editable_control=self._config.require_verified_editable_control,
                allow_terminal_typing=self._config.allow_terminal_typing,
                allow_sensitive_field_typing=self._config.allow_sensitive_field_typing,
                allow_replace_selection=allow_replace_selection,
            )
            is_multiline = len(lines) > 1
            if is_multiline and not inspection.multiline_capable:
                raise TextControlError(
                    "TEXT_TARGET_UNSUPPORTED",
                    f"Target '{inspection.app_display_name}' control is not classified as multiline-safe; literal multiline typing blocked.",
                )

            cp_count = len(text.replace("\r\n", "\n"))
            unit_count = len(text.replace("\r\n", "\n").encode("utf-16-le")) // 2

            if dry_run:
                return GuiTypingResult(
                    status="OK",
                    outcome=GuiTextOutcome.DRY_RUN_COMPLETED,
                    target_app=win.app_display_name,
                    target_window_id=win.window_id,
                    method="dry_run",
                    code_points_requested=cp_count,
                    code_points_submitted=0,
                    utf16_units_requested=unit_count,
                    utf16_units_submitted=0,
                    input_submission_complete=False,
                    actual_inserted_text_verified=False,
                    document_saved=False,
                    clipboard_used=False,
                    clipboard_restored=None,
                    side_effect_possible=False,
                    message=(
                        f"Dry-run: {cp_count} Unicode chars ready for {win.app_display_name} "
                        f"({inspection.classification.value}); no input events injected."
                    ),
                    extra={"target_inspection": inspection.to_dict()},
                )

            if use_clipboard_fallback:
                tx = execute_clipboard_paste_transaction(
                    text=text,
                    preserve_clipboard=self._config.preserve_clipboard,
                    allow_unpreservable_clipboard=self._config.allow_unpreservable_clipboard,
                    focus_ok_fn=lambda: self._guard.check_focus_intact(win),
                    adapter=self._clipboard_adapter,
                    send_vk_fn=self._send_vk_fn,
                )
                ver = verify_gui_insertion(
                    intended_text=text,
                    focused_hwnd=inspection.focused_hwnd,
                    allow_readback=allow_readback_verification,
                    readback_fn=self._readback_fn,
                )
                self._log_gui(app_id=win.app_id, outcome=ver.outcome.value, chars=cp_count, clip=True)
                return GuiTypingResult(
                    status="OK" if ver.verified else "WARNING",
                    outcome=ver.outcome,
                    target_app=win.app_display_name,
                    target_window_id=win.window_id,
                    method="clipboard_paste",
                    code_points_requested=cp_count,
                    code_points_submitted=cp_count,
                    utf16_units_requested=unit_count,
                    utf16_units_submitted=unit_count,
                    input_submission_complete=True,
                    actual_inserted_text_verified=ver.verified,
                    document_saved=False,
                    clipboard_used=True,
                    clipboard_restored=tx["clipboard_restored"],
                    side_effect_possible=True,
                    message=ver.message,
                    warnings=tx["warnings"],
                )

            deadline = time.monotonic() + float(timeout_seconds or self._config.operation_timeout_seconds)
            batch_res = submit_unicode_batches(
                lines=lines,
                chunk_characters=self._config.chunk_characters,
                typing_delay_ms=typing_delay_ms,
                deadline_monotonic=deadline,
                focus_ok_fn=(lambda: self._guard.check_focus_intact(win)) if self._config.stop_on_focus_loss else (lambda: True),
                send_unicode_fn=self._send_unicode_fn,
                send_vk_fn=self._send_vk_fn,
                cancel_token=cancel_token,
                sleep_fn=self._sleep_fn,
            )

            outcome: GuiTextOutcome = batch_res["outcome"]
            sub_cp = int(batch_res["code_points_submitted"])
            sub_units = int(batch_res["utf16_units_submitted"])
            if outcome != GuiTextOutcome.TEXT_INPUT_SUBMITTED_UNVERIFIED:
                status_str = "CANCELLED" if outcome == GuiTextOutcome.TEXT_INSERTION_CANCELLED else "FAILED"
                self._log_gui(app_id=win.app_id, outcome=outcome.value, chars=sub_cp, clip=False)
                return GuiTypingResult(
                    status=status_str,
                    outcome=outcome,
                    target_app=win.app_display_name,
                    target_window_id=win.window_id,
                    method="unicode_sendinput",
                    code_points_requested=cp_count,
                    code_points_submitted=sub_cp,
                    utf16_units_requested=unit_count,
                    utf16_units_submitted=sub_units,
                    input_submission_complete=False,
                    actual_inserted_text_verified=False,
                    document_saved=False,
                    clipboard_used=False,
                    clipboard_restored=None,
                    side_effect_possible=sub_cp > 0,
                    message=str(batch_res["message"]),
                    error_code=batch_res["error_code"],
                )

            ver = verify_gui_insertion(
                intended_text=text,
                focused_hwnd=inspection.focused_hwnd,
                allow_readback=allow_readback_verification,
                readback_fn=self._readback_fn,
            )
            self._log_gui(app_id=win.app_id, outcome=ver.outcome.value, chars=sub_cp, clip=False)
            return GuiTypingResult(
                status="OK" if ver.verified else "WARNING",
                outcome=ver.outcome,
                target_app=win.app_display_name,
                target_window_id=win.window_id,
                method="unicode_sendinput",
                code_points_requested=cp_count,
                code_points_submitted=sub_cp,
                utf16_units_requested=unit_count,
                utf16_units_submitted=sub_units,
                input_submission_complete=True,
                actual_inserted_text_verified=ver.verified,
                document_saved=False,
                clipboard_used=False,
                clipboard_restored=None,
                side_effect_possible=True,
                message=(
                    f"Bilkul sir, requested text {win.app_display_name} mein insert ho gaya hai."
                    if ver.verified
                    else ver.message
                ),
            )

    @staticmethod
    def _log_gui(*, app_id: str, outcome: str, chars: int, clip: bool) -> None:
        _GUI_TEXT_LOGGER.info(
            "app=%s outcome=%s chars=%s clipboard_used=%s",
            app_id,
            outcome,
            chars,
            clip,
        )
