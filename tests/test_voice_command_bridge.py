"""End-to-end mocked VoiceCommandBridge tests covering PTT -> VAD -> STT -> Normalizer -> BrainRouter -> ToolExecutor."""

from __future__ import annotations

import dataclasses
import math
import struct
import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.backend import FakeAudioBackend
from jarvis_lite.voice.capture import VoiceCaptureManager
from jarvis_lite.voice.interaction.models import VoiceExecutionMode, VoicePipelineStatus
from jarvis_lite.voice.recognition.provider import FakeSpeechRecognitionProvider
from jarvis_lite.voice.recognition.recognition_service import SpeechRecognitionService
from jarvis_lite.voice.voice_router import VoiceCommandBridge


class TestVoiceCommandBridge(unittest.TestCase):
    def test_end_to_end_fake_voice_to_confirmed_read_tool_and_context_followup(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize(
            runtime_overrides={
                "voice": {
                    "capture": {"enabled": True},
                    "stt": {"enabled": True, "privacy": {"allow_temporary_wav": True}},
                    "routing": {"enabled": True, "execution_mode": "review_and_confirm"},
                }
            }
        )
        try:
            cfg = snap.config
            samples = [int(4000 * math.sin(2.0 * math.pi * 440.0 * i / 16000.0)) for i in range(16000)]
            chunks = [(struct.pack("<320h", *samples[i : i + 320]), False) for i in range(0, len(samples), 320)]
            fake_audio = FakeAudioBackend(auto_push_chunks=chunks)
            budget = ResourceBudgetManager(cfg.performance, target_dir=Path("."))
            cap_mgr = VoiceCaptureManager(config=cfg, project_root=Path("."), budget_manager=budget, backend=fake_audio)
            stt_prov = FakeSpeechRecognitionProvider(
                config=cfg,
                raw_text="आवाज़ कितनी है?",
                detected_language="hi",
                no_speech_prob=0.04,
                avg_logprob=-0.2,
            )
            stt_svc = SpeechRecognitionService(config=cfg, project_root=Path("."), budget_manager=budget, provider=stt_prov)
            bridge = VoiceCommandBridge(command_service=app.command_service, config=cfg)

            cap = cap_mgr.capture_for_duration(seconds=1.0, trigger_mode="push_to_talk")
            tr = stt_svc.transcribe_capture(cap, language="auto")
            preview = bridge.process_transcript_result(tr, display_mode="bilingual")
            self.assertFalse(preview.executed)
            self.assertEqual(preview.execution_mode, VoiceExecutionMode.REVIEW_AND_CONFIRM)
            self.assertEqual(preview.status, VoicePipelineStatus.CONFIRMATION_REQUIRED)
            assert preview.proposal is not None and preview.reviewed_transcript is not None
            self.assertEqual(preview.proposal.tool_id, "audio.get_volume")
            self.assertIn("Roman Hindi:", preview.reviewed_transcript.display_text)

            # Confirm & execute harmless read tool audio.get_volume via real ToolExecutor
            executed = bridge.confirm_and_execute(
                preview,
                confirmation_id=preview.confirmation_id,
                channel="TRUSTED_TYPED_CONFIRM",
            )
            self.assertTrue(executed.executed)
            self.assertEqual(executed.status, VoicePipelineStatus.EXECUTED)

            # Contextual follow-up resolution tests
            bridge.session.record_verified_outcome(
                target_type="youtube_search",
                target_id="page_yt_1",
                display_label="Python tutorial",
                session_id=bridge.session.session_id,
                verified=True,
                metadata={"page_id": "page_yt_1"},
            )
            p_ord = bridge.process_raw_transcript_text("पहली वाली चलाओ।", reviewed_by_user=True)
            self.assertEqual(p_ord.status, VoicePipelineStatus.CONFIRMATION_REQUIRED)
            assert p_ord.proposal is not None
            self.assertEqual(p_ord.proposal.tool_id, "browser.open_video_result")
            self.assertEqual(p_ord.proposal.arguments["index"], 1)

            bridge.session.record_verified_outcome(
                target_type="media_player",
                target_id="page_yt_1",
                display_label="Python tutorial",
                session_id=bridge.session.session_id,
                verified=True,
            )
            p_pause = bridge.process_raw_transcript_text("Isko pause karo.", reviewed_by_user=True)
            assert p_pause.proposal is not None
            self.assertEqual(p_pause.proposal.tool_id, "browser.media_pause")

            bridge.session.record_verified_outcome(
                target_type="window",
                target_id="778899",
                display_label="Google Chrome",
                session_id=bridge.session.session_id,
                verified=True,
            )
            p_min = bridge.process_raw_transcript_text("Isko minimize karo.", reviewed_by_user=True)
            assert p_min.proposal is not None
            self.assertEqual(p_min.proposal.tool_id, "windows.minimize")
            self.assertEqual(p_min.proposal.arguments["window_id"], "778899")
            _ = dataclasses
        finally:
            app.shutdown()


if __name__ == "__main__":
    unittest.main()
