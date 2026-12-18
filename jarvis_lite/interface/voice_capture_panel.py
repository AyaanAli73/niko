"""Lightweight Tkinter Push-to-Talk, VAD, and Offline Transcript Review Panel (Phase 06 Parts 6.1–6.3)."""

from __future__ import annotations

import logging
import threading
from typing import Any

from jarvis_lite.core.logging_setup import LOGGER_NAMESPACE
from jarvis_lite.tools.contracts import TrustedInputSource
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.errors import VoiceCaptureError
from jarvis_lite.voice.models import CaptureResult
from jarvis_lite.voice.push_to_talk import PushToTalkController
from jarvis_lite.voice.recognition.language_policy import ALLOWED_STT_LANGUAGES
from jarvis_lite.voice.recognition.models import TranscriptResult


class VoiceCapturePanel:
    """Minimal Tkinter Push-to-Talk, transcript review, normalization, and confirmation window."""

    def __init__(
        self,
        *,
        manager: VoiceCaptureManager,
        stt_service: Any = None,
        voice_bridge: Any = None,
        wake_controller: Any = None,
        poll_interval_ms: int = 120,
        parent: Any = None,
    ) -> None:
        self._manager = manager
        self._stt_service = stt_service
        self._voice_bridge = voice_bridge
        self._wake_controller = wake_controller
        self._ptt = PushToTalkController(manager)
        self._poll_interval_ms = max(100, min(250, int(poll_interval_ms)))
        self._parent = parent
        self._logger = logging.getLogger(LOGGER_NAMESPACE)
        self._last_result: CaptureResult | None = None
        self._last_transcript: TranscriptResult | None = None
        self._last_pipeline: Any = None
        self._closed = False
        self._transcribing = False
        self._after_id: str | None = None
        self._cancel_token = threading.Event()
        self._worker_thread: threading.Thread | None = None

        import tkinter as tk
        from tkinter import ttk

        self._tk = tk
        self._root = tk.Toplevel(parent) if parent is not None else tk.Tk()
        self._root.title("JARVIS Lite — Push-to-Talk, Normalization & Transcript Review (Part 6.4)")
        self._root.geometry("580x620")
        self._root.resizable(False, False)

        container = ttk.Frame(self._root, padding=14)
        container.pack(fill="both", expand=True)

        self._device_var = tk.StringVar(value="Microphone: Not selected")
        self._state_var = tk.StringVar(
            value=f"State: {manager.lifecycle_state.value}"
        )
        self._meter_var = tk.StringVar(value="RMS: -96.0 dBFS | Peak: -96.0 dBFS | Elapsed: 0.00s")
        default_lang = "auto"
        if stt_service is not None:
            default_lang = str(stt_service.get_status().get("language", "auto"))
        self._lang_var = tk.StringVar(value=default_lang if default_lang in ALLOWED_STT_LANGUAGES else "auto")
        self._display_mode_var = tk.StringVar(value="original")
        self._stt_meta_var = tk.StringVar(value="Speech-to-Text: Idle (Review-gated; never auto-executes)")
        self._raw_transcript_var = tk.StringVar(value="")
        self._display_transcript_var = tk.StringVar(value="")
        self._critical_tokens_var = tk.StringVar(value="Critical Tokens: none")
        self._proposal_var = tk.StringVar(value="Proposed Action: none")
        self._edited_transcript_var = tk.StringVar(value="")
        self._wake_status_var = tk.StringVar(value="Mode: Push-to-Talk (Wake-word disabled)")
        self._hint_var = tk.StringVar(
            value="Hold [Hold to Talk] or [Space] to record; edit text if needed -> Re-Normalize -> Confirm."
        )

        ttk.Label(container, textvariable=self._device_var, wraplength=540).pack(
            anchor="w", pady=(0, 3)
        )
        ttk.Label(container, textvariable=self._wake_status_var, wraplength=540, foreground="#7c2d12").pack(
            anchor="w", pady=(0, 3)
        )
        ttk.Label(container, textvariable=self._state_var, wraplength=540).pack(
            anchor="w", pady=(0, 3)
        )
        ttk.Label(container, textvariable=self._meter_var, font=("Consolas", 9)).pack(
            anchor="w", pady=(0, 5)
        )

        self._level_bar = ttk.Progressbar(
            container, orient="horizontal", length=540, mode="determinate", maximum=100
        )
        self._level_bar.pack(fill="x", pady=(0, 6))

        lang_row = ttk.Frame(container)
        lang_row.pack(fill="x", pady=(0, 4))
        ttk.Label(lang_row, text="Language:").pack(side="left", padx=(0, 6))
        for code, lbl in (("auto", "Auto"), ("en", "EN"), ("hi", "HI")):
            ttk.Radiobutton(
                lang_row, text=lbl, value=code, variable=self._lang_var
            ).pack(side="left", padx=(0, 6))
        ttk.Label(lang_row, text=" | Display:").pack(side="left", padx=(6, 4))
        for dm_code, dm_lbl in (("original", "Original"), ("roman_hindi", "Roman"), ("bilingual", "Bilingual")):
            ttk.Radiobutton(
                lang_row, text=dm_lbl, value=dm_code, variable=self._display_mode_var, command=self._on_re_normalize
            ).pack(side="left", padx=(0, 4))

        self._ptt_button = ttk.Button(container, text="Hold to Talk (Space)")
        self._ptt_button.pack(fill="x", ipady=7, pady=(0, 6))

        ttk.Label(container, textvariable=self._stt_meta_var, wraplength=540).pack(
            anchor="w", pady=(2, 2)
        )
        ttk.Label(container, text="Raw Whisper Transcript (Verbatim Immutable):").pack(anchor="w")
        self._raw_entry = ttk.Entry(
            container, textvariable=self._raw_transcript_var, state="readonly"
        )
        self._raw_entry.pack(fill="x", pady=(2, 4))

        ttk.Label(container, text="Display Transcript (Optional Roman Hindi / Bilingual):").pack(anchor="w")
        ttk.Entry(container, textvariable=self._display_transcript_var, state="readonly").pack(fill="x", pady=(2, 4))

        ttk.Label(container, textvariable=self._critical_tokens_var, wraplength=540, foreground="#1e40af").pack(
            anchor="w", pady=(2, 2)
        )
        ttk.Label(container, textvariable=self._proposal_var, wraplength=540, foreground="#065f46").pack(
            anchor="w", pady=(2, 4)
        )

        ttk.Label(
            container,
            text="Review / Correction (Editing invalidates previous proposal & requires Re-Normalize):",
        ).pack(anchor="w")
        self._correction_entry = ttk.Entry(
            container, textvariable=self._edited_transcript_var
        )
        self._correction_entry.pack(fill="x", pady=(2, 6))

        action_row = ttk.Frame(container)
        action_row.pack(fill="x", pady=(0, 6))
        ttk.Button(action_row, text="Re-Normalize", command=self._on_re_normalize).pack(
            side="left", expand=True, fill="x", padx=(0, 3)
        )
        self._confirm_button = ttk.Button(
            action_row, text="Proceed / Confirm", command=self._on_confirm_execute, state="disabled"
        )
        self._confirm_button.pack(side="left", expand=True, fill="x", padx=3)
        ttk.Button(action_row, text="Retry STT", command=self._on_retry_stt).pack(
            side="left", expand=True, fill="x", padx=3
        )
        ttk.Button(action_row, text="Cancel", command=self._on_cancel).pack(
            side="left", expand=True, fill="x", padx=3
        )
        ttk.Button(action_row, text="Discard", command=self._on_discard).pack(
            side="left", expand=True, fill="x", padx=3
        )
        ttk.Button(action_row, text="Close", command=self.close).pack(
            side="left", expand=True, fill="x", padx=(3, 0)
        )

        ttk.Label(
            container, textvariable=self._hint_var, foreground="#555555", wraplength=480
        ).pack(anchor="w", pady=(4, 0))

        self._ptt_button.bind("<ButtonPress-1>", self._on_press)
        self._ptt_button.bind("<ButtonRelease-1>", self._on_release)
        self._root.bind("<KeyPress-space>", self._on_key_press_space)
        self._root.bind("<KeyRelease-space>", self._on_key_release_space)
        self._root.bind("<FocusOut>", self._on_focus_out)
        self._root.bind("<Escape>", lambda _evt: self._on_cancel())
        self._root.protocol("WM_DELETE_WINDOW", self.close)

        self._refresh_snapshot()
        self._schedule_poll()

    @property
    def last_result(self) -> CaptureResult | None:
        return self._last_result

    @property
    def last_transcript(self) -> TranscriptResult | None:
        return self._last_transcript

    @property
    def last_pipeline(self) -> Any:
        return self._last_pipeline

    def _on_key_press_space(self, event: Any = None) -> None:
        if event is not None and event.widget == self._correction_entry:
            return
        self._on_press(event)

    def _on_key_release_space(self, event: Any = None) -> None:
        if event is not None and event.widget == self._correction_entry:
            return
        self._on_release(event)

    def _on_press(self, _event: Any = None) -> None:
        if self._closed or self._ptt.is_pressed or self._transcribing:
            return
        self._cancel_token.clear()
        try:
            if self._wake_controller is not None:
                self._wake_controller.on_manual_ptt_start()
            self._ptt.press(
                cancel_token=self._cancel_token,
                input_source=TrustedInputSource.DESKTOP_GUI,
            )
        except VoiceCaptureError as exc:
            self._state_var.set(f"Error [{exc.error_code}]: {exc.message}")
        except Exception as exc:  # noqa: BLE001
            self._state_var.set(f"Error starting capture: {exc}")
        self._refresh_snapshot()

    def _on_release(self, _event: Any = None) -> None:
        if self._closed or not self._ptt.is_pressed:
            return
        try:
            res = self._ptt.release()
            if res is not None:
                self._last_result = res
                self._state_var.set(f"{res.state.value}: {res.message}")
                if res.success and not res.cancelled and self._stt_service is not None:
                    self._start_transcription_async(res)
        except VoiceCaptureError as exc:
            self._state_var.set(f"Error [{exc.error_code}]: {exc.message}")
        finally:
            if self._wake_controller is not None:
                try:
                    self._wake_controller.on_manual_ptt_complete()
                except Exception:  # noqa: BLE001
                    pass
        self._refresh_snapshot()

    def _on_retry_stt(self) -> None:
        if self._closed or self._transcribing:
            return
        if self._last_result is None or not self._last_result.pcm_bytes:
            self._stt_meta_var.set("No captured audio in memory to transcribe.")
            return
        if self._stt_service is None:
            self._stt_meta_var.set("Speech recognition service unavailable.")
            return
        self._cancel_token.clear()
        self._start_transcription_async(self._last_result)

    def _start_transcription_async(self, capture: CaptureResult) -> None:
        if self._stt_service is None or self._transcribing:
            return
        st = self._stt_service.get_status()
        if not st.get("enabled"):
            self._stt_meta_var.set("Speech-to-Text disabled in configuration ([voice.stt].enabled = false).")
            return

        self._transcribing = True
        self._state_var.set("TRANSCRIBING OFFLINE...")
        self._stt_meta_var.set(f"Transcribing offline with Whisper ({self._lang_var.get()})...")
        lang = self._lang_var.get()

        def _worker() -> None:
            tr = self._stt_service.transcribe_capture(
                capture,
                language=lang,
                cancel_token=self._cancel_token,
            )
            if not self._closed:
                try:
                    self._root.after(0, lambda: self._apply_transcript_result(tr))
                except Exception:  # noqa: BLE001
                    pass

        self._worker_thread = threading.Thread(target=_worker, daemon=True)
        self._worker_thread.start()

    def _apply_transcript_result(self, tr: TranscriptResult) -> None:
        self._transcribing = False
        self._last_transcript = tr
        if tr.status.value == "TRANSCRIBED":
            self._state_var.set("TRANSCRIPT READY (Preview-only)")
        elif tr.status.value == "TRANSCRIBED_REVIEW_REQUIRED":
            self._state_var.set("TRANSCRIPT REVIEW REQUIRED (Preview-only)")
        elif tr.status.value == "CANCELLED":
            self._state_var.set("CANCELLED: Speech recognition aborted.")
        else:
            self._state_var.set(f"FAILED [{tr.error_code or tr.status.value}]: {tr.message}")

        self._raw_transcript_var.set(tr.raw_text)
        self._edited_transcript_var.set(tr.raw_text)
        det = tr.detected_language or "n/a"
        flags = ", ".join(tr.quality_flags) if tr.quality_flags else "none"
        dur = f"{tr.transcription_duration_ms:.0f} ms"
        self._stt_meta_var.set(
            f"Status: {tr.status.value} | Detected: {det} | Duration: {dur} | "
            f"Cleanup: {tr.cleanup_status} | Flags: {flags}"
        )
        if self._voice_bridge is not None:
            try:
                p_res = self._voice_bridge.process_transcript_result(
                    tr,
                    display_mode=self._display_mode_var.get(),
                )
                self._apply_pipeline_result(p_res)
            except Exception as exc:  # noqa: BLE001
                self._proposal_var.set(f"Normalization error: {exc}")
        self._refresh_snapshot()

    def _apply_pipeline_result(self, p_res: Any) -> None:
        self._last_pipeline = p_res
        rev = p_res.reviewed_transcript
        if rev is not None:
            self._display_transcript_var.set(rev.display_text)
            cts = ", ".join(f"{c.category.value}:{c.normalized_interpretation}" for c in rev.normalized.critical_tokens)
            self._critical_tokens_var.set(f"Critical Tokens: {cts or 'none'}")
        prop = p_res.proposal
        if prop is not None:
            self._proposal_var.set(
                f"Proposed Action: {prop.tool_id or prop.command_id} | args={prop.arguments} | mode={p_res.execution_mode.value}"
            )
        else:
            self._proposal_var.set(f"Proposed Action: none ({p_res.status.value}: {p_res.message})")
        can_confirm = bool(p_res.confirmation_id and p_res.status.value == "CONFIRMATION_REQUIRED")
        self._confirm_button.configure(state="normal" if can_confirm else "disabled")

    def _on_re_normalize(self) -> None:
        if self._voice_bridge is None:
            return
        edited = self._edited_transcript_var.get().strip()
        if not edited:
            return
        try:
            if self._last_pipeline is not None and self._last_pipeline.reviewed_transcript is not None:
                p_res = self._voice_bridge.correct_and_reprocess(
                    self._last_pipeline.reviewed_transcript,
                    edited,
                    display_mode=self._display_mode_var.get(),
                )
            else:
                p_res = self._voice_bridge.process_raw_transcript_text(
                    edited,
                    display_mode=self._display_mode_var.get(),
                    reviewed_by_user=True,
                )
            self._apply_pipeline_result(p_res)
        except Exception as exc:  # noqa: BLE001
            self._proposal_var.set(f"Re-normalize failed: {exc}")

    def _on_confirm_execute(self) -> None:
        if self._voice_bridge is None or self._last_pipeline is None:
            return
        p_res = self._voice_bridge.confirm_and_execute(
            self._last_pipeline,
            confirmation_id=self._last_pipeline.confirmation_id,
            channel="TRUSTED_UI_BUTTON",
        )
        self._apply_pipeline_result(p_res)
        self._state_var.set(f"{p_res.status.value}: {p_res.message}")

    def _on_focus_out(self, _event: Any = None) -> None:
        if self._closed or not self._ptt.is_pressed:
            return
        try:
            res = self._ptt.on_focus_lost()
            if res is not None:
                self._last_result = res
                self._state_var.set(f"Focus lost — stopped cleanly ({res.duration_seconds:.2f}s)")
        except Exception:  # noqa: BLE001
            pass
        self._refresh_snapshot()

    def _on_cancel(self) -> None:
        self._cancel_token.set()
        try:
            if self._stt_service is not None and self._transcribing:
                self._stt_service.cancel_active()
            res = self._ptt.cancel()
            if res is not None:
                self._last_result = res
                self._state_var.set("CANCELLED: Recording aborted and temporary buffer discarded.")
        except Exception:  # noqa: BLE001
            pass
        self._refresh_snapshot()

    def _on_discard(self) -> None:
        discarded = self._manager.discard_last_recording()
        self._last_transcript = None
        self._last_pipeline = None
        self._raw_transcript_var.set("")
        self._display_transcript_var.set("")
        self._edited_transcript_var.set("")
        self._critical_tokens_var.set("Critical Tokens: none")
        self._proposal_var.set("Proposed Action: none")
        self._confirm_button.configure(state="disabled")
        self._stt_meta_var.set("Temporary audio & transcript preview cleared from memory.")
        if discarded:
            self._last_result = self._manager.last_result
            self._state_var.set("DISCARDED: Temporary audio and transcript cleared from memory.")
        else:
            self._state_var.set("Cleared preview; no temporary audio in memory.")
        self._refresh_snapshot()

    def _refresh_snapshot(self) -> None:
        snap = self._manager.get_indicator_snapshot()
        self._device_var.set(f"Microphone: {snap.device_name}")
        prov_tag = self._stt_service.get_status().get("provider_id", "disabled") if self._stt_service else "disabled"
        if self._wake_controller is not None:
            wst = self._wake_controller.get_status()
            ind = "MIC ACTIVE (WAKE ARMED)" if wst.get("listening_indicator_visible") else f"Push-to-Talk ({wst.get('state')})"
            self._wake_status_var.set(f"Mode: {ind} | STT Provider: {prov_tag}")
        else:
            self._wake_status_var.set(f"Mode: Push-to-Talk (Default) | STT Provider: {prov_tag}")
        if snap.active:
            clip_tag = " [CLIPPING!]" if snap.is_clipping else ""
            vad_tag = f" / {snap.vad_state}" if snap.vad_state not in {"IDLE", "RECORDING"} else ""
            self._state_var.set(f"State: RECORDING{vad_tag}{clip_tag} ({snap.elapsed_seconds:.2f}s)")
        elif not self._transcribing and not self._state_var.get().startswith(
            (
                "READY",
                "FAILED",
                "CANCELLED",
                "DISCARDED",
                "Error",
                "TRANSCRIPT",
                "TRANSCRIBING",
            )
        ):
            self._state_var.set(f"State: {snap.state.value} [{snap.vad_state}]")

        nf_str = f"{snap.noise_floor_dbfs:.1f} dBFS" if snap.noise_floor_dbfs is not None else "n/a"
        self._meter_var.set(
            f"RMS: {snap.rms_dbfs:.1f} dBFS | Peak: {snap.peak_dbfs:.1f} dBFS | "
            f"Noise: {nf_str} | {snap.elapsed_seconds:.2f}s"
        )
        bar_val = max(0.0, min(100.0, ((snap.rms_dbfs + 60.0) / 60.0) * 100.0))
        self._level_bar["value"] = bar_val

    def _schedule_poll(self) -> None:
        if self._closed:
            return
        self._refresh_snapshot()
        self._after_id = self._root.after(self._poll_interval_ms, self._schedule_poll)

    def run(self) -> CaptureResult | None:
        """Start the Tkinter modal loop cleanly until user closes the panel."""
        if self._parent is not None:
            self._root.wait_window()
        else:
            self._root.mainloop()
        return self._last_result

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._cancel_token.set()
        if self._after_id is not None:
            try:
                self._root.after_cancel(self._after_id)
            except Exception:  # noqa: BLE001
                pass
            self._after_id = None
        try:
            if self._stt_service is not None:
                self._stt_service.cancel_active()
            self._ptt.cancel()
            self._manager.discard_last_recording()
        except Exception:  # noqa: BLE001
            pass
        try:
            self._root.destroy()
        except Exception:  # noqa: BLE001
            pass
