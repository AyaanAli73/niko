"""Tests for Vosk asset verification, path traversal blocking, and heavy-worker resource policy."""

from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path

from jarvis_lite.brain.local_model.resource_policy import HeavyWorkerCoordinator
from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.recognition.errors import SttError
from jarvis_lite.voice.recognition.resource_policy import acquire_stt_worker_resources
from jarvis_lite.voice.recognition.vosk_asset_manager import (
    import_offline_vosk_model,
    plan_vosk_model_preparation,
)


class TestVoskResources(unittest.TestCase):
    def test_unhashed_approval_and_zip_traversal_blocked(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            vcfg = snap.config.voice.vosk
            plan = plan_vosk_model_preparation(config=vcfg, project_root=Path("."))
            self.assertTrue(plan.requires_manual_digest_approval)
            self.assertIsNone(plan.published_sha256)

            with tempfile.TemporaryDirectory() as td:
                bad_zip = Path(td) / "evil.zip"
                with zipfile.ZipFile(bad_zip, "w") as zf:
                    zf.writestr("../../outside.txt", "escape")

                with self.assertRaises(SttError) as ctx_unauth:
                    import_offline_vosk_model(
                        config=vcfg,
                        project_root=Path("."),
                        source_path=bad_zip,
                        approve_unhashed=False,
                    )
                self.assertEqual(ctx_unauth.exception.error_code, "STT_DOWNLOAD_NOT_AUTHORIZED")

                with self.assertRaises(SttError) as ctx_trav:
                    import_offline_vosk_model(
                        config=vcfg,
                        project_root=Path("."),
                        source_path=bad_zip,
                        approve_unhashed=True,
                    )
                self.assertEqual(ctx_trav.exception.error_code, "STT_MODEL_HASH_MISMATCH")
        finally:
            app.shutdown()

    def test_heavy_worker_mutual_exclusion_blocks_concurrent_whisper_and_vosk(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            budget = ResourceBudgetManager(snap.config.performance, target_dir=Path("."))
            coord = HeavyWorkerCoordinator()
            resv_whisper = acquire_stt_worker_resources(
                config=snap.config,
                budget_manager=budget,
                owner_id="whisper_cpp",
                coordinator=coord,
            )
            try:
                with self.assertRaises(SttError) as ctx:
                    acquire_stt_worker_resources(
                        config=snap.config,
                        budget_manager=budget,
                        owner_id="vosk_hi",
                        coordinator=coord,
                    )
                self.assertEqual(ctx.exception.error_code, "STT_RESOURCE_BLOCKED")
            finally:
                resv_whisper.release()
        finally:
            app.shutdown()
