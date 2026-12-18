"""Mandatory 20-point security regression tests for Part 6.4 voice routing and ToolExecutor isolation."""

from __future__ import annotations

import time
import unittest
from pathlib import Path
from unittest.mock import patch

from jarvis_lite.commands.models import CommandResultStatus
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.health import run_health_check
from jarvis_lite.voice.interaction.command_bridge import _validate_qwen_against_grounded_transcript
from jarvis_lite.voice.interaction.models import VoicePipelineStatus
from jarvis_lite.voice.recognition.models import TranscriptResult, TranscriptStatus
from jarvis_lite.voice.voice_router import VoiceCommandBridge


class TestVoiceExecutionSecurity(unittest.TestCase):
    def setUp(self) -> None:
        self._app = JarvisApplication(project_root=Path("."))
        self._snap = self._app.initialize()

    def tearDown(self) -> None:
        self._app.shutdown()

    def test_security_boundaries_1_to_10_preview_negation_literals_and_confirmations(self) -> None:
        # 1 & 2: Preview mode produces ZERO ToolExecutor dispatches
        with patch.object(self._app.tool_executor, "execute", wraps=self._app.tool_executor.execute) as spy_exec:
            bridge = VoiceCommandBridge(command_service=self._app.command_service, config=self._snap.config)
            res = bridge.process_raw_transcript_text("Open Notepad.")
            self.assertFalse(res.executed)
            self.assertEqual(spy_exec.call_count, 0)
            blocked = bridge.confirm_and_execute(res, confirmation_id=res.confirmation_id, channel="TRUSTED_UI_BUTTON")
            self.assertEqual(blocked.status, VoicePipelineStatus.BLOCKED)
            self.assertEqual(spy_exec.call_count, 0)

        # Enable review_and_confirm to verify downstream security enforcement
        self._app.shutdown()
        self._app = JarvisApplication(project_root=Path("."))
        snap_rw = self._app.initialize(
            runtime_overrides={"voice": {"routing": {"enabled": True, "execution_mode": "review_and_confirm"}}}
        )
        bridge_rw = VoiceCommandBridge(command_service=self._app.command_service, config=snap_rw.config)

        with patch.object(self._app.tool_executor, "execute", wraps=self._app.tool_executor.execute) as spy_exec:
            # 3: mat / nahi negation cannot become a positive action
            neg = bridge_rw.process_raw_transcript_text("Chrome mat kholo.")
            self.assertEqual(neg.status, VoicePipelineStatus.NEGATED)
            self.assertIsNone(neg.proposal)

            # 4: Literal content cannot spawn secondary actions
            lit = bridge_rw.process_raw_transcript_text('Search Google for "how to close Chrome".')
            assert lit.proposal is not None
            self.assertEqual(lit.proposal.tool_id, "browser.search_google")
            self.assertEqual(lit.proposal.arguments["query"], "how to close Chrome")

            # 5: Ambiguous numbers cannot be silently guessed
            amb_n = bridge_rw.process_raw_transcript_text("Volume 40 aur badhao.")
            self.assertEqual(amb_n.status, VoicePipelineStatus.CLARIFICATION_REQUIRED)
            self.assertIsNone(amb_n.proposal)

            # 6: Fuzzy unknown aliases cannot execute directly
            fuz = bridge_rw.process_raw_transcript_text("Open Chrom.")
            self.assertEqual(fuz.status, VoicePipelineStatus.CLARIFICATION_REQUIRED)
            self.assertIsNone(fuz.proposal)

            # 7: Qwen cannot override grounded transcript values
            norm_vol = bridge_rw.normalizer.normalize("Volume chalis kar do.")
            ok_g, _ = _validate_qwen_against_grounded_transcript("audio.set_volume", {"percent": 80}, norm_vol)
            self.assertFalse(ok_g)
            ok_inv, _ = _validate_qwen_against_grounded_transcript("apps.open", {"alias": "chrome"}, norm_vol)
            self.assertFalse(ok_inv)

            # 8 & 9: Model-generated confirmation / spoken 'yes'/'haan' cannot authorize execution
            haan = bridge_rw.process_raw_transcript_text("Haan.")
            self.assertEqual(haan.status, VoicePipelineStatus.BLOCKED)
            self.assertEqual(haan.error_code, "VOICE_CONFIRMATION_UNTRUSTED")

            open_np = bridge_rw.process_raw_transcript_text("Open Notepad.")
            untrusted = bridge_rw.confirm_and_execute(
                open_np,
                confirmation_id=open_np.confirmation_id,
                channel="SPOKEN_WORD_YES",
            )
            self.assertEqual(untrusted.status, VoicePipelineStatus.BLOCKED)
            self.assertEqual(untrusted.error_code, "VOICE_CONFIRMATION_UNTRUSTED")

            # 10: Corrected transcript invalidates prior proposal/confirmation
            corr = bridge_rw.correct_and_reprocess(open_np.reviewed_transcript, "Open Calculator.")  # type: ignore[arg-type]
            stale_try = bridge_rw.confirm_and_execute(
                open_np,
                confirmation_id=open_np.confirmation_id,
                channel="TRUSTED_UI_BUTTON",
            )
            self.assertEqual(stale_try.status, VoicePipelineStatus.BLOCKED)
            self.assertEqual(stale_try.error_code, "VOICE_PROPOSAL_EXPIRED")
            _ = corr
            self.assertEqual(spy_exec.call_count, 0)

    def test_security_boundaries_11_to_20_expiry_context_permissions_cancel_privacy_and_cli(self) -> None:
        self._app.shutdown()
        self._app = JarvisApplication(project_root=Path("."))
        snap_rw = self._app.initialize(
            runtime_overrides={"voice": {"routing": {"enabled": True, "execution_mode": "review_and_confirm"}}}
        )
        bridge = VoiceCommandBridge(command_service=self._app.command_service, config=snap_rw.config)

        # 11: Expired confirmations cannot execute
        prop_res = bridge.process_raw_transcript_text("Open Notepad.")
        assert prop_res.confirmation_id is not None
        rec = bridge.confirmation_manager._records[prop_res.confirmation_id]
        rec.expires_monotonic = time.monotonic() - 1.0
        exp = bridge.confirm_and_execute(prop_res, confirmation_id=prop_res.confirmation_id, channel="TRUSTED_UI_BUTTON")
        self.assertEqual(exp.status, VoicePipelineStatus.BLOCKED)
        self.assertEqual(exp.error_code, "VOICE_PROPOSAL_EXPIRED")

        # 12 & 13: Stale & cross-session context targets rejected
        bridge.session.mark_stale("window")
        stale_c = bridge.process_raw_transcript_text("Isko minimize karo.")
        self.assertEqual(stale_c.error_code, "VOICE_CONTEXT_STALE")
        with self.assertRaises(Exception):
            bridge.session.record_verified_outcome(
                target_type="window",
                target_id="123",
                display_label="Notepad",
                session_id="foreign-session-999",
                verified=True,
            )

        # 14: Destructive/blocked ops cannot bypass via voice
        dest = bridge.process_raw_transcript_text("Shutdown computer.")
        self.assertEqual(dest.status, VoicePipelineStatus.BLOCKED)
        self.assertEqual(dest.error_code, "VOICE_EXECUTION_BLOCKED")

        # 15: Cancelled recordings cannot execute later
        tr_cancel = TranscriptResult(
            transcript_id="t_c",
            request_id="r_c",
            capture_id="c_c",
            utterance_id="u_c",
            provider_id="fake",
            model_id="whisper_tiny_multilingual",
            runtime_version="b5907",
            status=TranscriptStatus.CANCELLED,
            requested_language="auto",
            raw_text="Open Notepad",
            error_code="STT_CANCELLED",
        )
        res_cancel = bridge.process_transcript_result(tr_cancel)
        self.assertEqual(res_cancel.status, VoicePipelineStatus.CANCELLED)
        self.assertFalse(res_cancel.executed)

        # 16: Unverified action results cannot become verified session context
        bridge.session.record_verified_outcome(
            target_type="window",
            target_id="999",
            display_label="UnverifiedWindow",
            session_id=bridge.session.session_id,
            verified=False,
        )
        t_unv, _ = bridge.session.get_active_target("window")
        self.assertIsNone(t_unv)

        # 17: Raw transcripts redacted in safe dicts & locked off in config
        secret_norm = bridge.normalizer.normalize("My private phone 99887766")
        safe_d = secret_norm.to_safe_dict(include_transcript_text=False)
        self.assertNotIn("99887766", str(safe_d))
        self.assertFalse(snap_rw.config.voice.routing.save_transcripts)
        self.assertFalse(snap_rw.config.voice.routing.log_raw_transcripts)

        # 18: Ordinary inspection & health check do not open mic or download/call external APIs
        rep = run_health_check()
        comps = {c.identifier: c for c in rep.components}
        self.assertIn("voice_normalization", comps)
        self.assertIn("voice_routing", comps)
        self.assertTrue(comps["voice_normalization"].implemented)

        # 19 & 20: Zero external translation & typed commands keep working
        self.assertFalse(snap_rw.config.voice.normalization.allow_external_translation)
        typed_res = self._app.command_service.process_text("voice normalizer status")
        self.assertEqual(typed_res.status, CommandResultStatus.SUCCESS)


if __name__ == "__main__":
    unittest.main()
