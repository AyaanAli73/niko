"""Offline visual capture & Tesseract OCR observation service (Phase 08 Part 8.3)."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.vision.models import ObservationStatus, PhysicalBounds, PrivacyClassification
from jarvis_lite.vision.visual.capture_admission import admit_capture_request
from jarvis_lite.vision.visual.capture_backend import (
    PillowScreenCaptureProvider,
    ScreenCaptureProvider,
    probe_capture_dependencies,
)
from jarvis_lite.vision.visual.errors import VisualObservationError
from jarvis_lite.vision.visual.image_preprocessor import preprocess_image_bytes
from jarvis_lite.vision.visual.image_validation import validate_image_budget
from jarvis_lite.vision.visual.models import (
    ImageTransform,
    OCRConfidenceCategory,
    OCRLine,
    OCRObservation,
    OCRWord,
)
from jarvis_lite.vision.visual.tesseract_assets import (
    probe_tesseract_runtime,
    resolve_tessdata_dir,
    resolve_tesseract_executable,
    validate_language_mode,
    verify_tessdata_assets,
)
from jarvis_lite.vision.visual.tesseract_runner import run_tesseract_tsv
from jarvis_lite.vision.visual.tsv_parser import parse_tesseract_tsv
from jarvis_lite.vision.visual.visual_references import OcrReferenceEntry, OcrReferenceStore
from jarvis_lite.vision.windows.foreground_resolver import ForegroundTargetResolver


def _failed_observation(
    *,
    session_id: str,
    request_id: str,
    language_mode: str,
    error_code: str,
    error_message: str,
) -> OCRObservation:
    return OCRObservation(
        observation_id=f"ocr-{uuid.uuid4().hex[:12]}",
        request_id=request_id or f"req-{uuid.uuid4().hex[:8]}",
        session_id=session_id or "default",
        language_mode=language_mode,
        status=ObservationStatus.FAILED,
        error_code=error_code,
        error_message=error_message,
    )


class OcrObservationService:
    """Read-only, memory-only screenshot capture & Tesseract OCR coordinator."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        capture_provider: ScreenCaptureProvider | None = None,
        foreground_resolver: ForegroundTargetResolver | None = None,
        tesseract_runner: Any = None,
        reference_store: OcrReferenceStore | None = None,
    ) -> None:
        self._config = config
        self._foreground_resolver = foreground_resolver or ForegroundTargetResolver()
        self._capture_provider = capture_provider or PillowScreenCaptureProvider(
            config=config,
            foreground_resolver=self._foreground_resolver,
        )
        self._tesseract_runner = tesseract_runner or run_tesseract_tsv
        self._store = reference_store or OcrReferenceStore(
            ttl_seconds=float(config.screen.ocr.observation_ttl_seconds)
        )
        self._lock = threading.RLock()

    @property
    def store(self) -> OcrReferenceStore:
        return self._store

    def get_status(self) -> dict[str, Any]:
        """Return read-only capture & OCR readiness without capturing any pixels."""
        cap_ok, cap_note = probe_capture_dependencies()
        runtime = probe_tesseract_runtime(self._config)
        lang = self._config.screen.ocr.language
        try:
            assets = verify_tessdata_assets(self._config, language_mode=lang)
        except VisualObservationError as exc:
            assets = {"available": False, "error_code": exc.code, "error_message": exc.message}

        return {
            "screen_enabled": self._config.screen.enabled,
            "capture_enabled": self._config.screen.enabled and self._config.screen.capture.enabled,
            "ocr_enabled": self._config.screen.enabled and self._config.screen.ocr.enabled,
            "capture_dependencies_available": cap_ok,
            "capture_note": cap_note,
            "tesseract_runtime": runtime,
            "tessdata_assets": assets,
            "language": lang,
            "psm": self._config.screen.ocr.page_segmentation_mode,
            "oem": self._config.screen.ocr.engine_mode,
            "preprocessing_mode": self._config.screen.ocr.preprocessing.mode,
            "privacy_locks": {
                "save_screenshots": self._config.screen.capture.save_screenshots,
                "save_processed_images": self._config.screen.ocr.privacy.save_processed_images,
                "save_raw_ocr_output": self._config.screen.ocr.privacy.save_raw_ocr_output,
                "allow_temporary_image_files": self._config.screen.ocr.privacy.allow_temporary_image_files,
                "allow_cloud_ocr": self._config.screen.ocr.privacy.allow_cloud_ocr,
                "allow_model_direct_observation": self._config.screen.ocr.privacy.allow_model_direct_observation,
            },
        }

    def _ensure_ocr_enabled(self, require_enabled: bool) -> None:
        if not require_enabled:
            return
        if not self._config.screen.enabled:
            raise VisualObservationError(
                "OCR_DISABLED",
                "Screen observation is disabled ([screen].enabled = false).",
            )
        if not self._config.screen.ocr.enabled:
            raise VisualObservationError(
                "OCR_DISABLED",
                "OCR is disabled ([screen.ocr].enabled = false).",
            )

    def inspect_active_window(
        self,
        *,
        session_id: str = "default",
        request_id: str = "",
        language: str = "",
        psm: int | None = None,
        preprocess_mode: str = "",
        cancel_event: threading.Event | None = None,
        require_enabled: bool = True,
    ) -> OCRObservation:
        lang_mode = language.strip() or self._config.screen.ocr.language
        req_id = request_id or f"req-{uuid.uuid4().hex[:8]}"
        sess_id = session_id or "default"
        try:
            self._ensure_ocr_enabled(require_enabled)
            target, auth = admit_capture_request(
                config=self._config,
                foreground_resolver=self._foreground_resolver,
                session_id=sess_id,
                request_id=req_id,
                approved_region=None,
                require_enabled=require_enabled,
            )
            frame = self._capture_provider.capture_approved_window(auth=auth, target=target)
            return self.recognize_png_bytes(
                png_bytes=frame.png_bytes,
                transform=frame.transform,
                capture_id=frame.capture_id,
                session_id=sess_id,
                request_id=req_id,
                target_hwnd=target.hwnd,
                target_pid=target.pid,
                target_identity_fingerprint=target.identity_fingerprint,
                target_bounds=target.bounds,
                privacy_classification=PrivacyClassification.PUBLIC_CHROME,
                language=lang_mode,
                psm=psm,
                preprocess_mode=preprocess_mode,
                cancel_event=cancel_event,
                require_enabled=require_enabled,
            )
        except VisualObservationError as exc:
            return _failed_observation(
                session_id=sess_id,
                request_id=req_id,
                language_mode=lang_mode,
                error_code=exc.code,
                error_message=exc.message,
            )

    def inspect_approved_region(
        self,
        *,
        approved_region: PhysicalBounds,
        session_id: str = "default",
        request_id: str = "",
        language: str = "",
        psm: int | None = None,
        preprocess_mode: str = "",
        cancel_event: threading.Event | None = None,
        require_enabled: bool = True,
    ) -> OCRObservation:
        lang_mode = language.strip() or self._config.screen.ocr.language
        req_id = request_id or f"req-{uuid.uuid4().hex[:8]}"
        sess_id = session_id or "default"
        try:
            self._ensure_ocr_enabled(require_enabled)
            target, auth = admit_capture_request(
                config=self._config,
                foreground_resolver=self._foreground_resolver,
                session_id=sess_id,
                request_id=req_id,
                approved_region=approved_region,
                require_enabled=require_enabled,
            )
            frame = self._capture_provider.capture_approved_window(auth=auth, target=target)
            return self.recognize_png_bytes(
                png_bytes=frame.png_bytes,
                transform=frame.transform,
                capture_id=frame.capture_id,
                session_id=sess_id,
                request_id=req_id,
                target_hwnd=target.hwnd,
                target_pid=target.pid,
                target_identity_fingerprint=target.identity_fingerprint,
                target_bounds=target.bounds,
                privacy_classification=PrivacyClassification.PUBLIC_CHROME,
                language=lang_mode,
                psm=psm,
                preprocess_mode=preprocess_mode,
                cancel_event=cancel_event,
                require_enabled=require_enabled,
            )
        except VisualObservationError as exc:
            return _failed_observation(
                session_id=sess_id,
                request_id=req_id,
                language_mode=lang_mode,
                error_code=exc.code,
                error_message=exc.message,
            )

    def recognize_png_bytes(
        self,
        *,
        png_bytes: bytes,
        transform: ImageTransform | None = None,
        capture_id: str = "",
        session_id: str = "default",
        request_id: str = "",
        target_hwnd: int = 0,
        target_pid: int = 0,
        target_identity_fingerprint: str = "",
        target_bounds: PhysicalBounds | None = None,
        privacy_classification: PrivacyClassification = PrivacyClassification.PUBLIC_CHROME,
        language: str = "",
        psm: int | None = None,
        preprocess_mode: str = "",
        cancel_event: threading.Event | None = None,
        require_enabled: bool = False,
        tesseract_exe: Path | None = None,
        tessdata_dir: Path | None = None,
        skip_asset_check: bool = False,
    ) -> OCRObservation:
        """Run bounded preprocessing and Tesseract OCR on in-memory PNG bytes."""
        lang_mode = language.strip() or self._config.screen.ocr.language
        req_id = request_id or f"req-{uuid.uuid4().hex[:8]}"
        sess_id = session_id or "default"
        try:
            self._ensure_ocr_enabled(require_enabled)
            if cancel_event is not None and cancel_event.is_set():
                raise VisualObservationError("CANCELLED", "OCR cancelled before preprocessing.")

            validated_lang = validate_language_mode(lang_mode)
            width, height, _ = validate_image_budget(
                png_bytes=png_bytes,
                config=self._config,
                is_processed=False,
            )

            base_transform = transform or ImageTransform(
                source_coordinate_space="physical_screen_pixels",
                original_image_width=width,
                original_image_height=height,
                crop_width=width,
                crop_height=height,
                processed_image_width=width,
                processed_image_height=height,
                mapping_verified=False,
            )
            processed_png, final_transform = preprocess_image_bytes(
                png_bytes=png_bytes,
                transform=base_transform,
                config=self._config.screen.ocr.preprocessing,
                mode_override=preprocess_mode,
            )
            validate_image_budget(
                png_bytes=processed_png,
                config=self._config,
                is_processed=True,
            )

            exe = tesseract_exe or resolve_tesseract_executable(self._config)
            if exe is None:
                raise VisualObservationError(
                    "OCR_RUNTIME_MISSING",
                    "Tesseract OCR executable not found locally.",
                )
            data_dir = tessdata_dir or resolve_tessdata_dir(self._config)
            if not skip_asset_check:
                assets = verify_tessdata_assets(self._config, language_mode=validated_lang)
                if not assets["available"]:
                    code = assets.get("error_code") or "OCR_LANGUAGE_MISSING"
                    raise VisualObservationError(
                        str(code),
                        f"Missing or invalid OCR language assets: {assets.get('missing_languages') or assets.get('invalid_assets')}",
                    )

            effective_psm = (
                int(psm) if psm is not None else int(self._config.screen.ocr.page_segmentation_mode)
            )
            tsv_bytes, _elapsed_ms = self._tesseract_runner(
                processed_png,
                exe,
                data_dir,
                language=validated_lang,
                psm=effective_psm,
                oem=int(self._config.screen.ocr.engine_mode),
                timeout_seconds=float(self._config.screen.ocr.timeout_seconds),
                max_output_bytes=int(self._config.screen.ocr.max_output_bytes),
                cancel_event=cancel_event,
            )

            words, lines, complete, trunc_reasons, warnings = parse_tesseract_tsv(
                tsv_bytes,
                final_transform,
                max_words=int(self._config.screen.ocr.max_words),
                privacy_classification=privacy_classification,
            )

            # Enforce max_text_characters bound conservatively.
            max_chars = int(self._config.screen.ocr.max_text_characters)
            kept_words: list[OCRWord] = []
            char_total = 0
            trunc_list = list(trunc_reasons)
            for w in words:
                added = len(w.safe_display_text) + (1 if kept_words else 0)
                if char_total + added > max_chars:
                    complete = False
                    if "max_text_characters_reached" not in trunc_list:
                        trunc_list.append("max_text_characters_reached")
                    break
                kept_words.append(w)
                char_total += added

            kept_refs = {w.word_reference for w in kept_words}
            kept_lines = tuple(
                ln for ln in lines if any(ref in kept_refs for ref in ln.ordered_word_references)
            )

            ttl = int(self._config.screen.ocr.observation_ttl_seconds)
            now_dt = datetime.now(timezone.utc)
            expires_dt = now_dt + timedelta(seconds=ttl)
            obs = OCRObservation(
                observation_id=f"ocr-{uuid.uuid4().hex[:12]}",
                request_id=req_id,
                session_id=sess_id,
                capture_id=capture_id,
                target_hwnd=target_hwnd,
                target_pid=target_pid,
                target_identity_fingerprint=target_identity_fingerprint,
                source_backend="tesseract_ocr",
                language_mode=validated_lang,
                engine_version=probe_tesseract_runtime(self._config).get("version", "") if tesseract_exe is None else "custom",
                image_transform=final_transform,
                observed_at=now_dt.isoformat(timespec="seconds"),
                expires_at=expires_dt.isoformat(timespec="seconds"),
                words=tuple(kept_words),
                lines=kept_lines,
                word_count=len(kept_words),
                line_count=len(kept_lines),
                complete=complete,
                truncation_reasons=tuple(trunc_list),
                warnings=warnings,
                status=ObservationStatus.OBSERVED,
            )
            self._store.register_observation(obs, target_bounds=target_bounds)
            return obs
        except VisualObservationError as exc:
            return _failed_observation(
                session_id=sess_id,
                request_id=req_id,
                language_mode=lang_mode,
                error_code=exc.code,
                error_message=exc.message,
            )

    def list_words(
        self,
        *,
        session_id: str = "default",
        min_confidence: float | None = None,
        category: OCRConfidenceCategory | None = None,
    ) -> tuple[OCRObservation | None, list[OCRWord]]:
        obs = self._store.get_latest_observation(session_id or "default")
        if obs is None:
            return None, []
        items = list(obs.words)
        if min_confidence is not None:
            items = [
                w for w in items if w.engine_confidence is not None and w.engine_confidence >= min_confidence
            ]
        if category is not None:
            items = [w for w in items if w.confidence_category == category]
        return obs, items

    def list_lines(self, *, session_id: str = "default") -> tuple[OCRObservation | None, list[OCRLine]]:
        obs = self._store.get_latest_observation(session_id or "default")
        if obs is None:
            return None, []
        return obs, list(obs.lines)

    def inspect_reference(
        self,
        *,
        session_id: str = "default",
        reference_id: str,
        revalidate_foreground: bool = True,
    ) -> tuple[bool, ObservationStatus, OcrReferenceEntry | None, str]:
        current_hwnd: int | None = None
        current_pid: int | None = None
        current_fp: str | None = None
        current_bounds: PhysicalBounds | None = None
        if revalidate_foreground:
            try:
                fg = self._foreground_resolver.resolve_active()
                if fg.found:
                    current_hwnd = fg.hwnd
                    current_pid = fg.pid
                    current_fp = fg.identity_fingerprint
                    current_bounds = fg.bounds
            except Exception:
                pass
        try:
            entry = self._store.resolve_reference(
                session_id=session_id or "default",
                reference_id=reference_id,
                current_hwnd=current_hwnd,
                current_pid=current_pid,
                current_fingerprint=current_fp,
                current_bounds=current_bounds,
            )
            return True, ObservationStatus.OBSERVED, entry, f"Verified OCR reference {entry.reference_id}."
        except VisualObservationError as exc:
            return False, ObservationStatus.FAILED, None, f"[{exc.code}] {exc.message}"

    def clear_context(self, *, session_id: str | None = None) -> dict[str, int]:
        if session_id:
            removed = self._store.clear_session(session_id)
            return {"removed_references": removed}
        return {"removed_references": 0}

    def shutdown(self) -> None:
        with self._lock:
            self._store._latest_by_session.clear()
            self._store._refs_by_session.clear()
            self._store._target_bounds_by_obs.clear()
