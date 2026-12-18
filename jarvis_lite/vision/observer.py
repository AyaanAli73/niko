"""Unified read-only ScreenObserverService entry point (Part 8.1 UIA foundation)."""

from __future__ import annotations

import threading
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.vision.browser.models import BrowserElementObservation, BrowserObservation
from jarvis_lite.vision.browser_view import BrowserObservationService
from jarvis_lite.vision.interaction import ScreenInteractionService
from jarvis_lite.vision.models import (
    ObservationStatus,
    PhysicalBounds,
    UIElementObservation,
    WindowObservation,
)
from jarvis_lite.vision.ocr import OcrObservationService
from jarvis_lite.vision.uia import WindowsUiaService
from jarvis_lite.vision.visual.models import OCRConfidenceCategory, OCRLine, OCRObservation, OCRWord
from jarvis_lite.vision.visual.visual_references import OcrReferenceEntry


class ScreenObserverService:
    """Facade unifying Part 8.1 UIA, Part 8.2 browser DOM, and Part 8.3 OCR observation."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        uia_service: WindowsUiaService | None = None,
        browser_view: BrowserObservationService | None = None,
        ocr_service: OcrObservationService | None = None,
        browser_service: Any = None,
    ) -> None:
        self._config = config
        self._uia = uia_service or WindowsUiaService(config=config)
        self._browser_view = browser_view or BrowserObservationService(
            config=config,
            browser_service=browser_service,
        )
        self._ocr = ocr_service or OcrObservationService(config=config)
        self._interaction = ScreenInteractionService(config=config, observer_service=self)

    @property
    def uia(self) -> WindowsUiaService:
        return self._uia

    @property
    def browser_view(self) -> BrowserObservationService:
        return self._browser_view

    @property
    def ocr(self) -> OcrObservationService:
        return self._ocr

    @property
    def interaction(self) -> ScreenInteractionService:
        return self._interaction

    def attach_browser_service(self, browser_service: Any) -> None:
        self._browser_view.attach_browser_service(browser_service)

    def inspect_browser_page(
        self,
        *,
        session_id: str = "default",
        request_id: str = "",
        max_elements: int | None = None,
        cancel_event: threading.Event | None = None,
        require_enabled: bool = True,
    ) -> BrowserObservation:
        return self._browser_view.observe_current_page(
            session_id=session_id,
            request_id=request_id,
            max_elements=max_elements,
            cancel_event=cancel_event,
            require_enabled=require_enabled,
        )

    def inspect_browser_element(
        self,
        *,
        session_id: str = "default",
        element_reference: str,
        revalidate_live: bool = True,
    ) -> tuple[bool, ObservationStatus, BrowserElementObservation | None, str]:
        return self._browser_view.inspect_element(
            session_id=session_id,
            element_reference=element_reference,
            revalidate_live=revalidate_live,
        )

    def inspect_active_window(
        self,
        *,
        session_id: str = "default",
        request_id: str = "",
        max_depth: int | None = None,
        max_elements: int | None = None,
        cancel_event: threading.Event | None = None,
        require_enabled: bool = True,
    ) -> WindowObservation:
        return self._uia.observe_active_window(
            session_id=session_id,
            request_id=request_id,
            max_depth=max_depth,
            max_elements=max_elements,
            cancel_event=cancel_event,
            require_enabled=require_enabled,
        )

    def list_controls(
        self,
        *,
        session_id: str = "default",
        control_type: str | None = None,
        visible_only: bool = False,
    ) -> tuple[WindowObservation | None, list[UIElementObservation]]:
        return self._uia.list_controls(session_id=session_id, control_type=control_type, visible_only=visible_only)

    def inspect_control(
        self,
        *,
        session_id: str = "default",
        element_reference: str,
        revalidate_foreground: bool = True,
    ) -> tuple[bool, ObservationStatus, UIElementObservation | None, str]:
        return self._uia.inspect_control(
            session_id=session_id,
            element_reference=element_reference,
            revalidate_foreground=revalidate_foreground,
        )

    def inspect_active_window_ocr(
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
        return self._ocr.inspect_active_window(
            session_id=session_id,
            request_id=request_id,
            language=language,
            psm=psm,
            preprocess_mode=preprocess_mode,
            cancel_event=cancel_event,
            require_enabled=require_enabled,
        )

    def inspect_approved_region_ocr(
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
        return self._ocr.inspect_approved_region(
            approved_region=approved_region,
            session_id=session_id,
            request_id=request_id,
            language=language,
            psm=psm,
            preprocess_mode=preprocess_mode,
            cancel_event=cancel_event,
            require_enabled=require_enabled,
        )

    def list_ocr_words(
        self,
        *,
        session_id: str = "default",
        min_confidence: float | None = None,
        category: OCRConfidenceCategory | None = None,
    ) -> tuple[OCRObservation | None, list[OCRWord]]:
        return self._ocr.list_words(
            session_id=session_id,
            min_confidence=min_confidence,
            category=category,
        )

    def list_ocr_lines(
        self,
        *,
        session_id: str = "default",
    ) -> tuple[OCRObservation | None, list[OCRLine]]:
        return self._ocr.list_lines(session_id=session_id)

    def inspect_ocr_reference(
        self,
        *,
        session_id: str = "default",
        reference_id: str,
        revalidate_foreground: bool = True,
    ) -> tuple[bool, ObservationStatus, OcrReferenceEntry | None, str]:
        return self._ocr.inspect_reference(
            session_id=session_id,
            reference_id=reference_id,
            revalidate_foreground=revalidate_foreground,
        )

    def clear_context(self, *, session_id: str | None = None) -> dict[str, int]:
        out = dict(self._uia.clear_context(session_id=session_id))
        ocr_cleared = self._ocr.clear_context(session_id=session_id)
        out["ocr_removed_references"] = ocr_cleared.get("removed_references", 0)
        if session_id:
            tgt_cleared = self._interaction.clear_session(session_id=session_id)
            out.update(tgt_cleared)
        return out

    def get_status(self) -> dict[str, Any]:
        st = dict(self._uia.get_status())
        st["browser_view"] = self._browser_view.get_status()
        st["ocr"] = self._ocr.get_status()
        return st

    def shutdown(self) -> None:
        self._uia.shutdown()
        self._browser_view.shutdown()
        self._ocr.shutdown()
        self._interaction.shutdown()
