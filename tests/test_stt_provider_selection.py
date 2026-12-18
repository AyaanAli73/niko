"""Tests for unified SpeechProviderRegistry and explicit provider selection (Part 6.5)."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.commands.models import CommandResultStatus, InputSource
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.models import RecognitionRequest
from jarvis_lite.voice.recognition.provider import (
    DisabledSpeechProvider,
    FakeSpeechRecognitionProvider,
)
from jarvis_lite.voice.recognition.provider_policy import ProviderReadinessState
from jarvis_lite.voice.recognition.provider_registry import SpeechProviderRegistry
from jarvis_lite.voice.recognition.provider_selection import ProviderSelectionController
from jarvis_lite.voice.recognition.recognition_service import SpeechRecognitionService


class TestSttProviderSelection(unittest.TestCase):
    def test_registry_reports_honest_states_and_keeps_whisper_multilingual(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            reg = SpeechProviderRegistry(config=snap.config, project_root=Path("."))
            descs = {d.provider_id: d for d in reg.list_providers()}
            self.assertEqual(set(descs), {"whisper_cpp", "vosk_hi", "vosk_en_us", "vosk_en_in"})
            self.assertTrue(descs["whisper_cpp"].supports_multilingual_hinglish)
            self.assertFalse(descs["vosk_hi"].supports_multilingual_hinglish)
            self.assertFalse(descs["vosk_en_us"].supports_multilingual_hinglish)
            # Without Vosk installed/enabled, Vosk stays DISABLED or DEPENDENCY_MISSING, never fake-verified
            self.assertIn(
                descs["vosk_hi"].state,
                {
                    ProviderReadinessState.DISABLED,
                    ProviderReadinessState.DEPENDENCY_MISSING,
                    ProviderReadinessState.ASSETS_MISSING,
                },
            )
            self.assertFalse(descs["vosk_hi"].operational_verified)
        finally:
            app.shutdown()

    def test_provider_selection_enforces_approval_concurrency_and_language(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize(runtime_overrides={"voice": {"stt": {"enabled": True}}})
        try:
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            sel = ProviderSelectionController(config=snap.config, project_root=Path("."), budget_manager=budget)
            curr = FakeSpeechRecognitionProvider(config=snap.config)

            with self.assertRaises(SttError) as ctx_unapproved:
                sel.select_provider(
                    provider_id="whisper_cpp",
                    current_provider=curr,
                    explicit_approval=False,
                )
            self.assertEqual(ctx_unapproved.exception.error_code, "STT_PROVIDER_SWITCH_DENIED")

            with self.assertRaises(SttError) as ctx_busy:
                sel.select_provider(
                    provider_id="whisper_cpp",
                    current_provider=curr,
                    recognition_active=True,
                )
            self.assertEqual(ctx_busy.exception.error_code, "STT_CONCURRENT_REQUEST_BLOCKED")

            # Valid switch succeeds cleanly and marks previous shutdown
            new_p, info = sel.select_provider(provider_id="whisper_cpp", current_provider=curr)
            self.assertEqual(info.selected_provider_id, "whisper_cpp")
            self.assertEqual(new_p.provider_id, "whisper_cpp")

            # CommandService blocks non-interactive workflow/voice sources from switching provider
            res = app.command_service.process_text(
                "speech provider whisper",
                input_source=InputSource.INTERNAL_WORKFLOW,
            )
            self.assertEqual(res.status, CommandResultStatus.FAILED)
            self.assertEqual(res.error_code, "STT_PROVIDER_SWITCH_DENIED")
        finally:
            app.shutdown()

    def test_service_blocks_unknown_provider_cleanly(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            svc = SpeechRecognitionService(
                config=snap.config,
                project_root=Path("."),
                budget_manager=budget,
                provider=DisabledSpeechProvider(),
            )
            with self.assertRaises(SttError) as ctx:
                svc.switch_provider("unknown_engine")
            self.assertEqual(ctx.exception.error_code, "STT_PROVIDER_UNSUPPORTED")
            # Direct transcribe when disabled stays safely disabled
            tr = svc.transcribe_request(RecognitionRequest(pcm_bytes=b"\x00" * 3200))
            self.assertEqual(tr.error_code, "STT_DISABLED")
        finally:
            app.shutdown()
