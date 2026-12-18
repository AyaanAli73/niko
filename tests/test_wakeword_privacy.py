"""Security & privacy regression tests for Part 6.5 wake-word, config locks, & voice confirmation."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.commands.models import CommandResultStatus, InputSource
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.voice.voice_router import VoiceCommandBridge


class TestWakewordPrivacyAndSecurity(unittest.TestCase):
    def test_config_rejects_unsafe_wakeword_and_vosk_overrides(self) -> None:
        unsafe_cases = [
            {"voice": {"wakeword": {"enable_on_application_startup": True}}},
            {"voice": {"wakeword": {"save_ambient_audio": True}}},
            {"voice": {"wakeword": {"treat_wake_as_auth": True}}},
            {"voice": {"wakeword": {"allow_direct_tool_execution": True}}},
            {"voice": {"wakeword": {"use_gpu": True}}},
            {"voice": {"wakeword": {"automatic_downloads": True}}},
            {"voice": {"vosk": {"automatic_downloads": True}}},
            {"voice": {"vosk": {"partial_execution_forbidden": False}}},
        ]
        for ov in unsafe_cases:
            app = JarvisApplication(project_root=Path("."))
            with self.assertRaises(Exception, msg=f"Expected rejection for {ov}"):
                app.initialize(runtime_overrides=ov)

    def test_ai_cannot_authorize_wake_listening_and_wake_cannot_execute_or_bypass_confirm(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize(
            runtime_overrides={
                "voice": {
                    "capture": {"enabled": True},
                    "routing": {"enabled": True, "execution_mode": "review_and_confirm"},
                }
            }
        )
        try:
            # 1. Automated workflow & spoken voice sources blocked from enabling wake word
            for bad_src in (InputSource.INTERNAL_WORKFLOW, InputSource.VOICE):
                res = app.command_service.process_text(
                    "enable wake word",
                    input_source=bad_src,
                )
                self.assertIn(res.status, {CommandResultStatus.FAILED, CommandResultStatus.INVALID_INPUT})
                self.assertIsNotNone(res.error_code)

            # 2. Negated & spoken-confirmation phrases remain strictly suppressed / blocked
            bridge = VoiceCommandBridge(command_service=app.command_service, config=snap.config)
            neg = bridge.process_raw_transcript_text("Hey Jarvis, Chrome mat kholo")
            self.assertEqual(neg.status.value, "NEGATED")
            self.assertFalse(neg.executed)

            prop_res = bridge.process_raw_transcript_text("Hey Jarvis, Notepad open karo")
            self.assertFalse(prop_res.executed)
            self.assertEqual(prop_res.status.value, "CONFIRMATION_REQUIRED")

            # Spoken word 'Haan' via VOICE channel cannot authorize confirmation!
            untrusted = bridge.confirm_and_execute(
                prop_res,
                confirmation_id=prop_res.confirmation_id,
                channel="VOICE_SPOKEN",
            )
            self.assertEqual(untrusted.error_code, "VOICE_CONFIRMATION_UNTRUSTED")
            self.assertFalse(untrusted.executed)
        finally:
            app.shutdown()
