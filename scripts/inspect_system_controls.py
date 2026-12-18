"""Read-only developer CLI for inspecting Windows audio, display brightness, battery, media, and power policy."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
import sys
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.audio import AudioToolService
from jarvis_lite.tools.display import DisplayToolService
from jarvis_lite.tools.media import MediaToolService
from jarvis_lite.tools.power import PowerToolService
from jarvis_lite.tools.system_control.models import SystemControlOperation
from jarvis_lite.tools.system_control.power_policy import (
    POWER_OPERATIONS,
    evaluate_power_policy,
)
from jarvis_lite.tools.windows_native.display_backend import WindowsDisplayBackend
from jarvis_lite.tools.windows_native.media_backend import WindowsMediaBackend


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.inspect_system_controls",
        description="Inspect Windows Core Audio, brightness, battery, media, and power policy (strictly read-only).",
    )
    parser.add_argument("--audio", action="store_true", help="Inspect default playback endpoint volume and mute.")
    parser.add_argument("--audio-devices", action="store_true", help="List playback audio endpoints.")
    parser.add_argument("--display", action="store_true", help="Inspect monitor brightness capabilities.")
    parser.add_argument("--battery", action="store_true", help="Inspect battery and AC power source status.")
    parser.add_argument("--media", action="store_true", help="Inspect optional media control support.")
    parser.add_argument("--power", action="store_true", help="Inspect power permission & confirmation policies.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    return parser


def _pkg_ver(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def collect_system_controls_inspection() -> dict[str, Any]:
    cfg = ConfigurationManager().load().config
    audio_svc = AudioToolService(config=cfg)
    disp_backend = WindowsDisplayBackend()
    disp_svc = DisplayToolService(config=cfg, backend=disp_backend)
    power_svc = PowerToolService(config=cfg)
    media_backend = WindowsMediaBackend()
    media_svc = MediaToolService(config=cfg, backend=media_backend)

    default_ep = audio_svc.get_default_device()
    devices_res = audio_svc.list_devices()
    # Read-only display probe directly from backend regardless of write enablement
    raw_displays = disp_backend.list_displays(preferred_backend=cfg.display.backend)
    bat_res = power_svc.battery_status()
    pwr_policies = {
        op.value: evaluate_power_policy(
            op,
            power_enabled=cfg.power.enabled,
            allow_lock=cfg.power.allow_lock,
            allow_sleep=cfg.power.allow_sleep,
            allow_hibernate=cfg.power.allow_hibernate,
            allow_shutdown=cfg.power.allow_shutdown,
            allow_restart=cfg.power.allow_restart,
            allow_sign_out=cfg.power.allow_sign_out,
            allow_system_shutdown_security=cfg.security.allow_system_shutdown,
            require_confirmation=cfg.power.require_confirmation,
            allow_force_actions=cfg.power.allow_force_actions,
        ).__dict__
        for op in sorted(POWER_OPERATIONS, key=lambda o: o.value)
    }

    return {
        "platform": platform.system(),
        "dependencies": {
            "python": platform.python_version(),
            "psutil": _pkg_ver("psutil"),
            "pycaw": _pkg_ver("pycaw"),
            "comtypes": _pkg_ver("comtypes"),
        },
        "audio": {
            "enabled": cfg.audio.enabled,
            "backend": cfg.audio.backend,
            "default_endpoint": default_ep.to_dict() if default_ep else None,
        },
        "audio_devices": devices_res.details if devices_res.details else {"status": devices_res.status.value},
        "display": {
            "control_enabled_in_config": cfg.display.enabled,
            "configured_backend": cfg.display.backend,
            "discovered_displays": [
                {
                    "display_id": d.display_id,
                    "display_name": d.display_name,
                    "backend": d.backend,
                    "supported": d.supported,
                    "current_percent": d.current_percent,
                }
                for d in raw_displays
            ],
            "service_probe_status": disp_svc.list_displays().status.value,
        },
        "battery": bat_res.details,
        "media": {
            "enabled": cfg.media.enabled,
            "native_smtc_available": media_backend.is_native_session_api_available(),
            "allow_global_media_key_fallback": cfg.media.allow_global_media_key_fallback,
            "status_probe": media_svc.status().safe_message,
        },
        "power": {
            "enabled": cfg.power.enabled,
            "require_confirmation": cfg.power.require_confirmation,
            "allow_force_actions": cfg.power.allow_force_actions,
            "policies": pwr_policies,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) and exc.code == 0 else 2

    if platform.system() != "Windows":
        print("Error: Windows system control inspection requires Windows.", file=sys.stderr)
        return 1

    show_all = not (
        args.audio or args.audio_devices or args.display or args.battery or args.media or args.power
    )
    full = collect_system_controls_inspection()
    selected: dict[str, Any] = {"dependencies": full["dependencies"]}
    if show_all or args.audio:
        selected["audio"] = full["audio"]
    if show_all or args.audio_devices:
        selected["audio_devices"] = full["audio_devices"]
    if show_all or args.display:
        selected["display"] = full["display"]
    if show_all or args.battery:
        selected["battery"] = full["battery"]
    if show_all or args.media:
        selected["media"] = full["media"]
    if show_all or args.power:
        selected["power"] = full["power"]

    if args.json:
        print(json.dumps(selected, indent=2, ensure_ascii=False))
        return 0

    print("Dependencies:", selected["dependencies"])
    if "audio" in selected:
        ep = selected["audio"]["default_endpoint"]
        print("\nAudio (Master Playback):")
        if ep:
            print(
                f"  Device: {ep['display_name']} | Volume={ep['volume_percent']}% | "
                f"Muted={ep['muted']} | State={ep['state']}"
            )
        else:
            print("  No active default playback endpoint found.")

    if "audio_devices" in selected:
        ad = selected["audio_devices"]
        devs = ad.get("devices", [])
        print(f"\nAudio Playback Devices ({len(devs)}):")
        for d in devs:
            marker = " [DEFAULT]" if d["is_default"] else ""
            print(f"  - {d['display_name']} ({d['state']}){marker}")

    if "display" in selected:
        disp = selected["display"]
        print(f"\nDisplay Brightness (config enabled={disp['control_enabled_in_config']}):")
        for d in disp["discovered_displays"]:
            print(
                f"  - {d['display_id']}: {d['display_name']} | backend={d['backend']} | "
                f"supported={d['supported']} | current={d['current_percent']}%"
            )

    if "battery" in selected:
        bat = selected["battery"]
        print("\nBattery & Power Source:")
        print(
            f"  present={bat['battery_present']}, percent={bat['percentage']}%, "
            f"source={bat['power_source']}, state={bat['charging_state']}"
        )

    if "media" in selected:
        med = selected["media"]
        print("\nMedia Control:")
        print(
            f"  enabled={med['enabled']}, native_smtc_available={med['native_smtc_available']}, "
            f"global_fallback={med['allow_global_media_key_fallback']}"
        )

    if "power" in selected:
        pw = selected["power"]
        print("\nRestricted Power Policy:")
        print(
            f"  enabled={pw['enabled']}, require_confirmation={pw['require_confirmation']}, "
            f"allow_force_actions={pw['allow_force_actions']}"
        )
        for name, pol in pw["policies"].items():
            if name in {SystemControlOperation.POWER_SHUTDOWN.value, SystemControlOperation.POWER_RESTART.value, SystemControlOperation.POWER_LOCK.value}:
                print(f"  - {name}: allowed={pol['allowed']} ({pol['error_code'] or 'OK'})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
