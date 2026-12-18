"""Unit tests for hardware, audio, prerequisites, and baseline collectors."""

from __future__ import annotations

import subprocess
import unittest
from unittest.mock import patch

from diagnostics.audio_devices import collect_audio_devices
from diagnostics.baseline import run_baseline_sampling
from diagnostics.hardware import _run_powershell_json, collect_gpu_info
from diagnostics.prerequisites import collect_prerequisites


class TestHardwareAndCollectors(unittest.TestCase):
    def test_missing_dedicated_gpu_handled_gracefully(self) -> None:
        with patch("diagnostics.hardware._run_powershell_json", return_value=None):
            gpus = collect_gpu_info()
        self.assertEqual(len(gpus), 1)
        self.assertEqual(gpus[0].detection_status, "unavailable")
        self.assertIsNone(gpus[0].vram_mib)

    def test_subprocess_timeout_handling(self) -> None:
        with patch("diagnostics.hardware.platform.system", return_value="Windows"), patch(
            "diagnostics.hardware.subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd="powershell", timeout=5),
        ):
            res = _run_powershell_json("Get-Date", timeout_sec=5)
        self.assertIsNone(res)

    def test_missing_microphone_warning(self) -> None:
        with patch("diagnostics.audio_devices.platform.system", return_value="Windows"), patch(
            "diagnostics.audio_devices._query_windows_audio_endpoints",
            return_value=["Speakers (Realtek Audio)"],
        ):
            audio = collect_audio_devices()
        self.assertEqual(audio.capture_devices, [])
        self.assertEqual(audio.playback_devices, ["Speakers (Realtek Audio)"])
        self.assertEqual(audio.verification_status, "manual_verification_required")
        self.assertTrue(any("microphone" in w.lower() for w in audio.warnings))

    def test_missing_optional_prerequisites(self) -> None:
        with patch("diagnostics.prerequisites.shutil.which", return_value=None), patch(
            "diagnostics.prerequisites.importlib.util.find_spec", return_value=None
        ):
            status = collect_prerequisites()
        psutil_item = next(i for i in status.items if i.name == "psutil")
        self.assertEqual(psutil_item.category, "optional")
        self.assertEqual(psutil_item.status, "missing")

    def test_baseline_sampling_mocked_metrics(self) -> None:
        cpu_vals = iter([10.0, 30.0, 20.0])
        mem_vals = iter([(4000.0, 50.0), (3500.0, 55.0), (3800.0, 52.0)])
        clock_vals = iter([0.0, 3.0])

        metrics = run_baseline_sampling(
            duration_seconds=3.0,
            scenario="idle",
            interval_seconds=1.0,
            cpu_reader=lambda: next(cpu_vals),
            mem_reader=lambda: next(mem_vals),
            sleep_fn=lambda _: None,
            clock_fn=lambda: next(clock_vals),
        )
        self.assertEqual(metrics.sample_count, 3)
        self.assertEqual(metrics.avg_cpu_percent, 20.0)
        self.assertEqual(metrics.peak_cpu_percent, 30.0)
        self.assertEqual(metrics.min_available_ram_mib, 3500.0)
        self.assertEqual(metrics.memory_pressure, "normal")


if __name__ == "__main__":
    unittest.main()
