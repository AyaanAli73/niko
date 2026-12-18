"""Tests for Final Phase 06 Quality Gate & Section 33 honest readiness schema."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.voice.evaluation import build_phase_06_readiness_report
from jarvis_lite.voice.stt import SpeechProviderRegistry


class TestVoiceQualityGate(unittest.TestCase):
    def test_missing_human_20_utterance_audio_keeps_phase_06_verification_pending(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            reg = SpeechProviderRegistry(config=snap.config, project_root=Path("."))
            rep = build_phase_06_readiness_report(
                config=snap.config,
                project_root=Path("."),
                registry=reg,
                quiet_eval={"status": "VERIFICATION_PENDING", "applicable_samples": 0},
                noisy_eval={"status": "VERIFICATION_PENDING", "applicable_samples": 0},
                critical_token_metrics={},
                wakeword_metrics={"status": "DISABLED"},
                resource_measurements={},
                actual_execution_verification={"verified_via_mock_and_offline_sapi": True},
                security_results={"all_passed": True},
                original_checkpoint_results={},
                mandatory_tests_passed=True,
            )
            self.assertFalse(rep["phase_06_complete"])
            self.assertFalse(rep["phase_07_ready"])
            self.assertEqual(rep["overall_status"], "VERIFICATION_PENDING")
            required_keys = {
                "schema_version",
                "project",
                "phase",
                "overall_status",
                "phase_06_complete",
                "phase_07_ready",
                "core_voice_status",
                "enabled_providers",
                "disabled_providers",
                "wakeword_status",
                "privacy_status",
                "quiet_room_evaluation",
                "noisy_environment_evaluation",
                "critical_token_metrics",
                "wakeword_metrics",
                "resource_measurements",
                "actual_execution_verification",
                "security_results",
                "original_checkpoint_results",
                "blockers",
                "warnings",
                "pending_verification",
                "source_fingerprint",
                "configuration_fingerprint",
                "model_and_runtime_fingerprints",
            }
            self.assertTrue(required_keys.issubset(set(rep.keys())))
        finally:
            app.shutdown()

    def test_quality_gate_cli_quick_json_runs_cleanly_without_mic(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "scripts.voice_quality_gate", "--quick", "--json"],
            cwd=".",
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        data = json.loads(proc.stdout)
        self.assertIn("source_fingerprint", data)
        self.assertIn("privacy_status", data)
        self.assertTrue(data["privacy_status"]["default_activation_mode"] == "push_to_talk")
