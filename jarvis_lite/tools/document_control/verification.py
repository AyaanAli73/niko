"""Honest post-activation verification distinguishing activation acceptance from window observation."""

from __future__ import annotations

import ctypes
import platform
import threading
import time
from collections.abc import Callable
from pathlib import Path

from jarvis_lite.tools.application_registry.models import ProcessRecord, WindowObservation
from jarvis_lite.tools.application_registry.windows.process_reader import find_matching_processes
from jarvis_lite.tools.application_registry.windows.window_reader import (
    find_visible_windows_for_pids,
)
from jarvis_lite.tools.document_control.document_launcher import RawLaunchResult
from jarvis_lite.tools.document_control.models import (
    DocumentLaunchOutcome,
    DocumentOpenOutcome,
    DocumentTarget,
    ViewerResolution,
)


def _read_hwnd_title(hwnd: int) -> str:
    if platform.system() != "Windows" or not hwnd:
        return ""
    try:
        user32 = ctypes.windll.user32
        length = int(user32.GetWindowTextLengthW(hwnd))
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return str(buf.value or "")
    except Exception:  # noqa: BLE001
        return ""


def verify_document_launch(
    *,
    target: DocumentTarget,
    viewer: ViewerResolution,
    raw: RawLaunchResult,
    timeout_seconds: float = 3.0,
    process_finder: Callable[..., list[ProcessRecord]] = find_matching_processes,
    window_finder: Callable[[set[int]], list[WindowObservation]] = find_visible_windows_for_pids,
    cancel_token: threading.Event | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> DocumentLaunchOutcome:
    """Observe process & visible-window state conservatively (never kills existing viewers)."""
    if not raw.accepted:
        return DocumentLaunchOutcome(
            status="FAILED",
            outcome=DocumentOpenOutcome.DOCUMENT_OPEN_FAILED,
            document_id=target.document_id,
            root_id=target.root_id,
            relative_path=target.relative_path,
            viewer_app_id=viewer.app_id,
            viewer_display_name=viewer.display_name,
            activation_accepted=False,
            process_observed=False,
            window_observed=False,
            document_identity_verified=False,
            spawned_pid=None,
            side_effect_possible=False,
            error_code=raw.error_code or "DOCUMENT_OPEN_FAILED",
            message=raw.message,
        )

    expected_exes: tuple[str, ...] = ()
    if viewer.executable_path is not None:
        expected_exes = (viewer.executable_path.name,)
    elif viewer.app_id:
        expected_exes = (f"{viewer.app_id}.exe",)

    deadline = time.monotonic() + min(max(0.5, float(timeout_seconds)), 6.0)
    matched_pids: list[int] = []
    matched_hwnds: list[int] = []
    title_matched = False
    target_stem = Path(target.display_name).stem.casefold()
    target_name_cf = target.display_name.casefold()

    while True:
        if cancel_token is not None and cancel_token.is_set():
            return DocumentLaunchOutcome(
                status="CANCELLED",
                outcome=DocumentOpenOutcome.DOCUMENT_ACTIVATION_REQUESTED,
                document_id=target.document_id,
                root_id=target.root_id,
                relative_path=target.relative_path,
                viewer_app_id=viewer.app_id,
                viewer_display_name=viewer.display_name,
                activation_accepted=True,
                process_observed=bool(matched_pids or raw.spawned_pid),
                window_observed=bool(matched_hwnds),
                document_identity_verified=False,
                spawned_pid=raw.spawned_pid,
                verified_window_ids=tuple(matched_hwnds),
                side_effect_possible=True,
                error_code="CANCELLED",
                message="Document open verification cancelled after OS activation was requested.",
            )

        if expected_exes:
            procs = process_finder(expected_exes, expected_exe_path=None)
            pids = {p.pid for p in procs}
            if raw.spawned_pid:
                pids.add(raw.spawned_pid)
            wins = window_finder(pids) if pids else []
            matched_pids = sorted(pids)
            matched_hwnds = [w.hwnd for w in wins]
            for w in wins:
                raw_title = getattr(w, "title", None)
                t_cf = (str(raw_title) if raw_title is not None else _read_hwnd_title(w.hwnd)).casefold()
                if target_name_cf in t_cf or (len(target_stem) >= 3 and target_stem in t_cf):
                    title_matched = True
                    break

        if title_matched and matched_hwnds:
            return DocumentLaunchOutcome(
                status="OK",
                outcome=DocumentOpenOutcome.DOCUMENT_OPEN_VERIFIED,
                document_id=target.document_id,
                root_id=target.root_id,
                relative_path=target.relative_path,
                viewer_app_id=viewer.app_id,
                viewer_display_name=viewer.display_name,
                activation_accepted=True,
                process_observed=True,
                window_observed=True,
                document_identity_verified=True,
                spawned_pid=raw.spawned_pid,
                verified_window_ids=tuple(matched_hwnds),
                side_effect_possible=True,
                message=f"Bilkul sir, selected {target.document_type.value} open ho gaya hai ({viewer.display_name}).",
            )

        if time.monotonic() >= deadline:
            break
        sleep_fn(0.2)

    if matched_hwnds or matched_pids or raw.spawned_pid is None:
        return DocumentLaunchOutcome(
            status="OK",
            outcome=DocumentOpenOutcome.DOCUMENT_ACTIVATION_REQUESTED,
            document_id=target.document_id,
            root_id=target.root_id,
            relative_path=target.relative_path,
            viewer_app_id=viewer.app_id,
            viewer_display_name=viewer.display_name,
            activation_accepted=True,
            process_observed=bool(matched_pids or raw.spawned_pid),
            window_observed=bool(matched_hwnds),
            document_identity_verified=False,
            spawned_pid=raw.spawned_pid,
            verified_window_ids=tuple(matched_hwnds),
            side_effect_possible=True,
            message=(
                f"Sir, {viewer.display_name} ko document open karne ki request bhej di hai "
                "(existing/external viewer tab identity alag se read-back verify nahi hoti)."
            ),
        )

    return DocumentLaunchOutcome(
        status="OK",
        outcome=DocumentOpenOutcome.DOCUMENT_OPEN_UNVERIFIED,
        document_id=target.document_id,
        root_id=target.root_id,
        relative_path=target.relative_path,
        viewer_app_id=viewer.app_id,
        viewer_display_name=viewer.display_name,
        activation_accepted=True,
        process_observed=False,
        window_observed=False,
        document_identity_verified=False,
        spawned_pid=raw.spawned_pid,
        side_effect_possible=True,
        message="Document activation accepted, lekin viewer window abhi observe nahi hui.",
    )
