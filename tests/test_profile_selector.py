"""Unit tests for the deterministic profile recommendation engine."""

from __future__ import annotations

import unittest

from diagnostics.baseline import BaselineMetrics
from diagnostics.hardware import CPUInfo, DriveStorageInfo, MemoryInfo, StorageInfo
from diagnostics.profile_selector import select_profile
from diagnostics.system_info import SystemInfo


def _make_system(supported: bool = True) -> SystemInfo:
    return SystemInfo(
        os_name="Windows" if supported else "Linux",
        windows_edition="Home" if supported else None,
        windows_version="11" if supported else None,
        windows_build=22631 if supported else None,
        os_architecture="AMD64" if supported else "x86",
        python_architecture="64bit" if supported else "32bit",
        python_version="3.14.4",
        supports_x64_runtime=supported,
        is_os_compatible=supported,
        compatibility_notes=[] if supported else ["Unsupported OS/arch."],
    )


def _make_cpu(threads: int = 8, avx: str = "supported", avx2: str = "supported") -> CPUInfo:
    return CPUInfo(
        manufacturer="GenuineIntel",
        model_name="Test CPU",
        architecture="AMD64",
        physical_cores=max(1, threads // 2),
        logical_processors=threads,
        current_utilization_percent=10.0,
        avg_utilization_percent=10.0,
        current_freq_mhz=2400.0,
        max_freq_mhz=3600.0,
        avx_support=avx,
        avx2_support=avx2,
        sse42_support="supported",
        instruction_detection_method="mock",
    )


def _make_memory(total_mib: float, avail_mib: float, pressure: bool = False) -> MemoryInfo:
    return MemoryInfo(
        total_mib=total_mib,
        available_mib=avail_mib,
        used_mib=total_mib - avail_mib,
        usage_percent=90.0 if pressure else 50.0,
        swap_total_mib=2048.0,
        swap_used_mib=512.0,
        swap_percent=25.0,
        high_memory_pressure=pressure,
    )


def _make_storage(free_gib: float = 50.0, status: str = "ok") -> StorageInfo:
    warnings = ["Low disk space."] if status in {"advisory", "critical"} else []
    return StorageInfo(
        system_drive="C:",
        project_drive="C:",
        drives_differ=False,
        drives=[
            DriveStorageInfo(
                drive="C:",
                role="project",
                total_gib=256.0,
                used_gib=256.0 - free_gib,
                free_gib=free_gib,
                free_percent=round((free_gib / 256.0) * 100.0, 1),
                media_type="SSD",
            )
        ],
        project_free_gib=free_gib,
        budget_status=status,
        warnings=warnings,
    )


class TestProfileSelector(unittest.TestCase):
    def test_ultra_lite_4gb_ram(self) -> None:
        rec = select_profile(
            system=_make_system(),
            cpu=_make_cpu(threads=4),
            memory=_make_memory(4096.0, 1800.0),
            storage=_make_storage(),
        )
        self.assertEqual(rec.recommended_hardware_profile, "Ultra Lite")
        self.assertEqual(rec.recommended_runtime_profile, "Ultra Lite")

    def test_balanced_8gb_ram(self) -> None:
        rec = select_profile(
            system=_make_system(),
            cpu=_make_cpu(threads=4),
            memory=_make_memory(8192.0, 4500.0),
            storage=_make_storage(),
        )
        self.assertEqual(rec.recommended_hardware_profile, "Balanced")
        self.assertEqual(rec.recommended_runtime_profile, "Balanced")
        self.assertEqual(rec.eligibility_status, "eligible")

    def test_enhanced_16gb_ram(self) -> None:
        rec = select_profile(
            system=_make_system(),
            cpu=_make_cpu(threads=8),
            memory=_make_memory(16384.0, 10000.0),
            storage=_make_storage(),
        )
        self.assertEqual(rec.recommended_hardware_profile, "Enhanced")
        self.assertEqual(rec.recommended_runtime_profile, "Enhanced")

    def test_runtime_downgrade_under_high_memory_pressure(self) -> None:
        baseline = BaselineMetrics(
            scenario="browser-open",
            duration_seconds=5.0,
            sample_count=5,
            avg_cpu_percent=30.0,
            peak_cpu_percent=55.0,
            avg_available_ram_mib=4000.0,
            min_available_ram_mib=3500.0,
            memory_pressure="high",
        )
        rec = select_profile(
            system=_make_system(),
            cpu=_make_cpu(threads=8),
            memory=_make_memory(8192.0, 3500.0, pressure=True),
            storage=_make_storage(),
            baseline=baseline,
        )
        self.assertEqual(rec.recommended_hardware_profile, "Balanced")
        self.assertEqual(rec.recommended_runtime_profile, "Ultra Lite")

    def test_low_disk_space_warning(self) -> None:
        rec = select_profile(
            system=_make_system(),
            cpu=_make_cpu(threads=8),
            memory=_make_memory(8192.0, 4500.0),
            storage=_make_storage(free_gib=3.0, status="critical"),
        )
        self.assertTrue(any("Low disk space" in w for w in rec.warnings))

    def test_unknown_avx_support_warning(self) -> None:
        rec = select_profile(
            system=_make_system(),
            cpu=_make_cpu(threads=8, avx="unknown", avx2="unknown"),
            memory=_make_memory(8192.0, 4500.0),
            storage=_make_storage(),
        )
        self.assertTrue(any("AVX/AVX2" in w for w in rec.warnings))

    def test_unsupported_architecture(self) -> None:
        rec = select_profile(
            system=_make_system(supported=False),
            cpu=_make_cpu(threads=4),
            memory=_make_memory(8192.0, 4500.0),
            storage=_make_storage(),
        )
        self.assertEqual(rec.recommended_hardware_profile, "Unsupported")
        self.assertEqual(rec.eligibility_status, "incompatible")


if __name__ == "__main__":
    unittest.main()
