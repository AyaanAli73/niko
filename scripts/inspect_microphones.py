"""Developer CLI utility for read-only host microphone discovery and format checking."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.voice.devices import enumerate_input_devices  # noqa: E402
from jarvis_lite.voice.sounddevice_backend import SoundDeviceAudioBackend  # noqa: E402


def inspect_microphones_data(
    *,
    include_excluded: bool = False,
    check_formats: bool = False,
    target_query: str | None = None,
) -> dict[str, Any]:
    """Query host microphone endpoints safely without activating any recording stream."""
    backend = SoundDeviceAudioBackend()
    available = backend.is_available()
    if not available:
        return {
            "backend": backend.backend_name,
            "available": False,
            "error": backend.unavailable_reason(),
            "microphones": [],
        }

    devices = enumerate_input_devices(backend, include_excluded=include_excluded)
    if target_query:
        q = target_query.strip().lower()
        devices = [
            d
            for d in devices
            if q == str(d.device_index)
            or q == d.device_id.lower()
            or q in d.disambiguated_label.lower()
            or q in d.name.lower()
        ]

    probe_rates = (16000, 44100, 48000)
    records: list[dict[str, Any]] = []
    for d in devices:
        entry = d.to_safe_dict()
        if check_formats and d.is_selectable:
            fmt_matrix: dict[str, bool] = {}
            for ch in (1, 2):
                if ch > d.max_input_channels:
                    continue
                for rate in probe_rates:
                    ok, _ = backend.check_format_support(
                        d.device_index, channels=ch, samplerate=rate, dtype="int16"
                    )
                    fmt_matrix[f"{rate}Hz_ch{ch}_int16"] = ok
            entry["format_support"] = fmt_matrix
        records.append(entry)

    return {
        "backend": backend.backend_name,
        "available": True,
        "default_input_index": backend.default_input_index(),
        "total_listed": len(records),
        "selectable_count": sum(1 for d in devices if d.is_selectable),
        "excluded_count": sum(1 for d in devices if not d.is_selectable),
        "microphones": records,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect available Windows microphones (read-only)."
    )
    parser.add_argument("--list", action="store_true", help="List detected microphone endpoints.")
    parser.add_argument(
        "--formats", action="store_true", help="Probe common 16k/44.1k/48k int16 input settings."
    )
    parser.add_argument(
        "--include-excluded",
        action="store_true",
        help="Include filtered loopback/Stereo Mix endpoints.",
    )
    parser.add_argument(
        "--device", default=None, help="Filter by device index, ID, or name substring."
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    payload = inspect_microphones_data(
        include_excluded=args.include_excluded,
        check_formats=args.formats,
        target_query=args.device,
    )
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0 if payload.get("available") else 1

    print("=" * 68)
    print("  JARVIS LITE - MICROPHONE DISCOVERY (READ-ONLY)")
    print("=" * 68)
    print(f"Backend          : {payload.get('backend')} (available={payload.get('available')})")
    if not payload.get("available"):
        print(f"Error            : {payload.get('error')}")
        return 1
    print(f"Selectable Mics  : {payload.get('selectable_count')}")
    print(f"Excluded Inputs  : {payload.get('excluded_count')}")
    for mic in payload.get("microphones", []):
        tag = (
            "[DEFAULT]"
            if mic.get("is_default_input")
            else ("         " if mic.get("is_selectable") else "[EXCLUDED]")
        )
        print(
            f"  {tag} [{mic['device_index']:>2}] {mic['disambiguated_label']} "
            f"(id={mic['device_id']}, ch={mic['max_input_channels']}, default_rate={mic['default_samplerate']}Hz)"
        )
        if not mic.get("is_selectable") and mic.get("exclusion_reason"):
            print(f"             Reason: {mic['exclusion_reason']}")
        if "format_support" in mic:
            supported = [k for k, v in mic["format_support"].items() if v]
            print(f"             Supported: {', '.join(supported) if supported else 'none'}")
    print("=" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
