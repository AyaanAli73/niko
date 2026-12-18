"""Native Windows display brightness backend using COM WMI and Win32 DXVA2."""

from __future__ import annotations

import contextlib
import ctypes
import platform
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class RawDisplayBrightness:
    """Low-level display brightness descriptor from WMI or DXVA2."""

    display_id: str
    display_name: str
    backend: str  # WINDOWS_WMI, WINDOWS_DXVA2, UNSUPPORTED
    supported: bool
    current_percent: int | None
    min_value: int | None
    max_value: int | None
    supported_levels: tuple[int, ...] | None
    native_instance: str = ""
    warnings: tuple[str, ...] = ()


class DisplayBackendProtocol(Protocol):
    """Protocol abstracting display brightness probing and mutation."""

    def list_displays(self, *, preferred_backend: str = "auto") -> list[RawDisplayBrightness]: ...

    def get_brightness(self, display_id: str, *, preferred_backend: str = "auto") -> RawDisplayBrightness: ...

    def set_brightness(
        self, display_id: str, percent: int, *, preferred_backend: str = "auto"
    ) -> RawDisplayBrightness: ...


@contextlib.contextmanager
def _com_apartment() -> Iterator[None]:
    if platform.system() != "Windows":
        yield
        return
    hr = ctypes.windll.ole32.CoInitializeEx(None, 0x2)
    should_uninit = hr in (0, 1)
    try:
        yield
    finally:
        if should_uninit:
            ctypes.windll.ole32.CoUninitialize()


def _parse_wmi_levels(raw_levels: Any) -> tuple[int, ...] | None:
    if isinstance(raw_levels, (tuple, list)):
        vals = sorted({int(x) for x in raw_levels if 0 <= int(x) <= 100})
        return tuple(vals) if vals else None
    return None


class WindowsDisplayBackend:
    """Pure Windows COM WMI + Win32 DXVA2 brightness adapter without PowerShell."""

    def _query_wmi(self) -> list[RawDisplayBrightness]:
        if platform.system() != "Windows":
            return []
        displays: list[RawDisplayBrightness] = []
        with _com_apartment():
            try:
                import comtypes.client  # type: ignore[import-untyped]

                loc = comtypes.client.CreateObject("WbemScripting.SWbemLocator")
                svc = loc.ConnectServer(".", r"root\wmi")
                items = svc.ExecQuery("SELECT * FROM WmiMonitorBrightness")
                for idx, it in enumerate(items, start=1):
                    props = {p.Name: p.Value for p in it.Properties_}
                    inst = str(props.get("InstanceName") or f"WMI-{idx}")
                    cur = props.get("CurrentBrightness")
                    levels = _parse_wmi_levels(props.get("Level"))
                    cur_int = int(cur) if cur is not None else None
                    displays.append(
                        RawDisplayBrightness(
                            display_id=f"D{idx}",
                            display_name=f"Internal Display ({inst.split('\\')[1] if '\\' in inst else inst})",
                            backend="WINDOWS_WMI",
                            supported=True,
                            current_percent=cur_int,
                            min_value=0,
                            max_value=100,
                            supported_levels=levels,
                            native_instance=inst,
                        )
                    )
            except Exception:  # noqa: BLE001
                return []
        return displays

    def _set_wmi(self, instance_name: str, percent: int) -> bool:
        with _com_apartment():
            import comtypes.client  # type: ignore[import-untyped]

            loc = comtypes.client.CreateObject("WbemScripting.SWbemLocator")
            svc = loc.ConnectServer(".", r"root\wmi")
            methods = svc.ExecQuery("SELECT * FROM WmiMonitorBrightnessMethods")
            for m in methods:
                props = {p.Name: p.Value for p in m.Properties_}
                if str(props.get("InstanceName") or "") == instance_name:
                    m.WmiSetBrightness(1, int(percent))
                    return True
        return False

    def _query_dxva2_list(self) -> list[RawDisplayBrightness]:
        """Inspect physical monitor handles via dxva2.dll cleanly without leaking handles."""
        if platform.system() != "Windows":
            return []
        from ctypes import wintypes

        class _PHYSICAL_MONITOR(ctypes.Structure):
            _fields_ = [
                ("hPhysicalMonitor", wintypes.HANDLE),
                ("szPhysicalMonitorDescription", wintypes.WCHAR * 128),
            ]

        user32 = ctypes.windll.user32
        try:
            dxva2 = ctypes.windll.dxva2
        except Exception:  # noqa: BLE001
            return []

        results: list[RawDisplayBrightness] = []
        monitors: list[int] = []

        enum_proc = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            wintypes.HMONITOR,
            wintypes.HDC,
            ctypes.POINTER(wintypes.RECT),
            wintypes.LPARAM,
        )

        def _cb(hmon, _hdc, _lprect, _lparam):
            monitors.append(int(hmon))
            return True

        user32.EnumDisplayMonitors(None, None, enum_proc(_cb), 0)
        for idx, hmon in enumerate(monitors, start=1):
            count = wintypes.DWORD(0)
            if not dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(wintypes.HMONITOR(hmon), ctypes.byref(count)):
                continue
            if count.value == 0:
                continue
            arr = (_PHYSICAL_MONITOR * count.value)()
            if not dxva2.GetPhysicalMonitorsFromHMONITOR(wintypes.HMONITOR(hmon), count.value, arr):
                continue
            try:
                for sub_i in range(count.value):
                    pm = arr[sub_i]
                    cur_val = wintypes.DWORD(0)
                    min_val = wintypes.DWORD(0)
                    max_val = wintypes.DWORD(0)
                    ok = bool(
                        dxva2.GetMonitorBrightness(
                            pm.hPhysicalMonitor,
                            ctypes.byref(min_val),
                            ctypes.byref(cur_val),
                            ctypes.byref(max_val),
                        )
                    )
                    pct: int | None = None
                    if ok and max_val.value > min_val.value:
                        pct = int(round((cur_val.value - min_val.value) * 100.0 / (max_val.value - min_val.value)))
                    desc = pm.szPhysicalMonitorDescription.strip() or f"Monitor {idx}.{sub_i + 1}"
                    results.append(
                        RawDisplayBrightness(
                            display_id=f"D{len(results) + 1}",
                            display_name=desc,
                            backend="WINDOWS_DXVA2" if ok else "UNSUPPORTED",
                            supported=ok,
                            current_percent=pct,
                            min_value=int(min_val.value) if ok else None,
                            max_value=int(max_val.value) if ok else None,
                            supported_levels=None,
                            native_instance=f"hmonitor:{hmon}:{sub_i}",
                            warnings=() if ok else ("DDC/CI brightness not supported or disabled on this monitor.",),
                        )
                    )
            finally:
                dxva2.DestroyPhysicalMonitors(count.value, arr)
        return results

    def _set_dxva2(self, native_instance: str, percent: int) -> bool:
        if platform.system() != "Windows":
            return False
        from ctypes import wintypes

        class _PHYSICAL_MONITOR(ctypes.Structure):
            _fields_ = [
                ("hPhysicalMonitor", wintypes.HANDLE),
                ("szPhysicalMonitorDescription", wintypes.WCHAR * 128),
            ]

        parts = native_instance.split(":")
        if len(parts) != 3 or parts[0] != "hmonitor":
            return False
        hmon = int(parts[1])
        sub_idx = int(parts[2])
        dxva2 = ctypes.windll.dxva2
        count = wintypes.DWORD(0)
        if not dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(wintypes.HMONITOR(hmon), ctypes.byref(count)):
            return False
        if sub_idx >= count.value:
            return False
        arr = (_PHYSICAL_MONITOR * count.value)()
        if not dxva2.GetPhysicalMonitorsFromHMONITOR(wintypes.HMONITOR(hmon), count.value, arr):
            return False
        try:
            pm = arr[sub_idx]
            cur_val = wintypes.DWORD(0)
            min_val = wintypes.DWORD(0)
            max_val = wintypes.DWORD(0)
            if not dxva2.GetMonitorBrightness(
                pm.hPhysicalMonitor,
                ctypes.byref(min_val),
                ctypes.byref(cur_val),
                ctypes.byref(max_val),
            ):
                return False
            lo, hi = int(min_val.value), int(max_val.value)
            if hi <= lo:
                return False
            native_target = int(round(lo + (percent / 100.0) * (hi - lo)))
            return bool(dxva2.SetMonitorBrightness(pm.hPhysicalMonitor, wintypes.DWORD(native_target)))
        finally:
            dxva2.DestroyPhysicalMonitors(count.value, arr)

    def list_displays(self, *, preferred_backend: str = "auto") -> list[RawDisplayBrightness]:
        pref = preferred_backend.lower()
        if pref in {"wmi", "auto"}:
            wmi_list = self._query_wmi()
            if wmi_list or pref == "wmi":
                return wmi_list
        if pref in {"dxva2", "auto"}:
            return self._query_dxva2_list()
        return []

    def get_brightness(self, display_id: str, *, preferred_backend: str = "auto") -> RawDisplayBrightness:
        for d in self.list_displays(preferred_backend=preferred_backend):
            if d.display_id.lower() == display_id.lower():
                return d
        raise RuntimeError(f"DISPLAY_NOT_FOUND: Display '{display_id}' not found.")

    def set_brightness(
        self, display_id: str, percent: int, *, preferred_backend: str = "auto"
    ) -> RawDisplayBrightness:
        target = self.get_brightness(display_id, preferred_backend=preferred_backend)
        if not target.supported:
            raise RuntimeError("UNSUPPORTED_BRIGHTNESS: Monitor does not expose Windows brightness control.")
        if target.backend == "WINDOWS_WMI":
            if not self._set_wmi(target.native_instance, percent):
                raise RuntimeError("BRIGHTNESS_WRITE_FAILED: WmiSetBrightness failed.")
        elif target.backend == "WINDOWS_DXVA2":
            if not self._set_dxva2(target.native_instance, percent):
                raise RuntimeError("BRIGHTNESS_WRITE_FAILED: SetMonitorBrightness failed.")
        else:
            raise RuntimeError("UNSUPPORTED_BRIGHTNESS: No writable brightness backend available.")
        return self.get_brightness(display_id, preferred_backend=preferred_backend)
