"""Read-only CLI inspector for JARVIS Lite Part 6.4 voice routing & execution posture."""

from __future__ import annotations

import argparse
import json
from typing import Sequence

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.voice.stt import collect_stt_diagnostics
from jarvis_lite.voice.voice_router import collect_voice_routing_diagnostics


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect Part 6.4 voice routing, review gates, and security policy (read-only).")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    args = parser.parse_args(argv)

    mgr = ConfigurationManager()
    snap = mgr.load()
    root = mgr.get_paths().project_root
    stt_diag = collect_stt_diagnostics(config=snap.config, project_root=root, deep_hash_verify=False)
    rdiag = collect_voice_routing_diagnostics(
        snap.config,
        stt_assets_verified=bool(stt_diag["verification"]["verified"]),
    )
    if args.json:
        print(json.dumps(rdiag, indent=2))
    else:
        print(
            f"Voice Routing (Part 6.4): status={rdiag['overall_status']} | enabled={rdiag['enabled']} | "
            f"mode={rdiag['effective_execution_mode']} | review={rdiag['require_transcript_review']} | "
            f"voice_confirm_bypass={rdiag['allow_voice_confirmation_for_mutations']} | "
            f"auto_exec={rdiag['allow_automatic_execution']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
