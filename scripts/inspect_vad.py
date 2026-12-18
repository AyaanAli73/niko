"""Developer CLI for read-only inspection of Part 6.2 VAD policies and thresholds."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jarvis_lite.config.manager import ConfigurationManager  # noqa: E402
from jarvis_lite.voice.vad import collect_vad_diagnostics  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 6.2 VAD configuration & policies (read-only).")
    parser.add_argument("--status", action="store_true", help="Show VAD enablement and status.")
    parser.add_argument("--config", action="store_true", help="Show effective [voice.vad] settings.")
    parser.add_argument("--thresholds", action="store_true", help="Show onset/offset hysteresis thresholds.")
    parser.add_argument("--limits", action="store_true", help="Show frame/pre-roll/post-roll/duration limits.")
    parser.add_argument("--policies", action="store_true", help="Show privacy & conservative trimming policies.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    cfg_mgr = ConfigurationManager(project_root=PROJECT_ROOT)
    snap = cfg_mgr.load()
    diag = collect_vad_diagnostics(snap.config)

    if args.json:
        print(json.dumps(diag, indent=2))
        return 0

    print("=" * 68)
    print("  JARVIS LITE - VOICE ACTIVITY DETECTION INSPECTION (READ-ONLY)")
    print("=" * 68)
    show_all = not (args.status or args.config or args.thresholds or args.limits or args.policies)
    if show_all or args.status:
        print(f"Enabled                : {diag['enabled']} (backend={diag['backend']})")
        print(f"Capture Opt-In Enabled : {diag['capture_enabled']}")
        print(f"STT Implemented        : {diag['stt_implemented']}")
    if show_all or args.thresholds or args.config:
        t = diag["effective_thresholds_uncalibrated"]
        print(f"Uncalibrated Thresholds: onset={t['onset_dbfs']} dBFS, offset={t['offset_dbfs']} dBFS")
    if show_all or args.limits or args.config:
        print(
            f"Frame & Padding        : frame={diag['frame_duration_ms']}ms ({diag['samples_per_frame']} samples), "
            f"pre={diag['pre_roll_ms']}ms, post={diag['post_roll_ms']}ms, trailing_silence={diag['trailing_silence_ms']}ms"
        )
    if show_all or args.policies:
        p = diag["privacy"]
        print(
            f"Policies               : internal_pauses={diag['preserve_internal_pauses']}, "
            f"conservative_trim={diag['conservative_trimming']}, auto_endpoint={diag['live_auto_endpoint_configured']}, "
            f"save_audio={p['save_audio']}, log_payload={p['log_audio_payload']}"
        )
    print("=" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
