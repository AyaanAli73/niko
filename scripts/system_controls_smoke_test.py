"""Opt-in controlled Windows Core Audio smoke verification with endpoint binding and safe restoration."""

from __future__ import annotations

import argparse
import platform
from dataclasses import dataclass

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.tools.audio import AudioToolService
from jarvis_lite.tools.system_control.models import SystemControlStatus


@dataclass
class AudioSmokeOutcome:
    passed: bool
    message: str
    endpoint_name: str | None = None
    original_volume: int | float | None = None
    original_muted: bool | None = None
    requested_volume: int | float | None = None
    observed_volume: int | float | None = None
    restored: bool = False


def run_audio_smoke(*, authorize_real_change: bool = False, test_volume_percent: int = 25) -> AudioSmokeOutcome:
    """Inspect default playback endpoint and optionally run a bounded set->readback->restore cycle."""
    if platform.system() != "Windows":
        return AudioSmokeOutcome(passed=False, message="Audio smoke test is Windows-only.")
    if not (5 <= test_volume_percent <= 50):
        return AudioSmokeOutcome(passed=False, message="Conservative smoke volume must stay between 5% and 50%.")

    cfg = ConfigurationManager().load().config
    svc = AudioToolService(config=cfg)
    ep = svc.get_default_device()
    if ep is None:
        return AudioSmokeOutcome(passed=False, message="No default playback audio endpoint found.")

    before_res = svc.get_volume()
    if before_res.status != SystemControlStatus.SUCCESS_VERIFIED:
        return AudioSmokeOutcome(
            passed=False,
            endpoint_name=ep.display_name,
            message=f"Read-only volume probe failed: {before_res.safe_message}",
        )

    orig_vol = ep.volume_percent
    orig_mute = ep.muted

    if not authorize_real_change:
        return AudioSmokeOutcome(
            passed=True,
            endpoint_name=ep.display_name,
            original_volume=orig_vol,
            original_muted=orig_mute,
            message=(
                f"Dry/read-only smoke passed on '{ep.display_name}' "
                f"(volume={orig_vol}%, muted={orig_mute}). Pass --authorize-change for mutation check."
            ),
        )

    # Pick a safe target different from original volume so mutation & read-back are genuinely observed
    target = test_volume_percent if orig_vol != test_volume_percent else (test_volume_percent + 5)
    set_res = svc.set_volume(target)
    if set_res.status not in {SystemControlStatus.SUCCESS_VERIFIED, SystemControlStatus.ADJUSTED_VALUE_VERIFIED}:
        return AudioSmokeOutcome(
            passed=False,
            endpoint_name=ep.display_name,
            original_volume=orig_vol,
            original_muted=orig_mute,
            requested_volume=target,
            observed_volume=set_res.observed_value_after,
            message=f"Volume mutation verification failed: {set_res.safe_message}",
        )

    # Restore exact original state if original volume was known
    restored = False
    restore_note = ""
    if orig_vol is not None:
        r_res = svc.set_volume(orig_vol)
        restored = r_res.status in {SystemControlStatus.SUCCESS_VERIFIED, SystemControlStatus.ADJUSTED_VALUE_VERIFIED}
        restore_note = f"restored={restored} ({r_res.observed_value_after}%)"

    return AudioSmokeOutcome(
        passed=restored,
        endpoint_name=ep.display_name,
        original_volume=orig_vol,
        original_muted=orig_mute,
        requested_volume=target,
        observed_volume=set_res.observed_value_after,
        restored=restored,
        message=(
            f"Endpoint='{ep.display_name}' | orig={orig_vol}% -> set={target}% "
            f"(observed={set_res.observed_value_after}%, {set_res.verification_level.value}) | {restore_note}"
        ),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Opt-in Windows Core Audio smoke verification.")
    parser.add_argument(
        "--authorize-change",
        action="store_true",
        help="Explicitly authorize temporary conservative volume change and automatic restoration.",
    )
    parser.add_argument("--percent", type=int, default=25, help="Conservative test volume (5..50).")
    args = parser.parse_args(argv)
    out = run_audio_smoke(authorize_real_change=args.authorize_change, test_volume_percent=args.percent)
    print(out.message)
    return 0 if out.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
