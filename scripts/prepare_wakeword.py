"""Plan, verify, or offline-import optional openWakeWord ONNX assets (never auto-downloads)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.voice.wakeword import (
    import_offline_wakeword_assets,
    plan_wakeword_preparation,
    verify_wakeword_assets,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan or verify optional Hey Jarvis openWakeWord ONNX assets.")
    parser.add_argument("--plan", action="store_true", help="Show storage, dependency & CC BY-NC-SA 4.0 license plan.")
    parser.add_argument("--verify", action="store_true", help="Verify local ONNX wake-word files.")
    parser.add_argument("--offline-import", default="", help="Directory containing openWakeWord ONNX files.")
    parser.add_argument(
        "--approve-noncommercial",
        action="store_true",
        help="Acknowledge CC BY-NC-SA 4.0 non-commercial pretrained model license & manual digest.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config.voice.wakeword

    if args.offline_import:
        rep = import_offline_wakeword_assets(
            config=cfg,
            project_root=root,
            source_dir=Path(args.offline_import),
            approve_noncommercial_and_unhashed=bool(args.approve_noncommercial),
        )
        print(json.dumps(rep.to_dict(), indent=2) if args.json else f"Imported wake assets: verified={rep.verified}")
        return 0 if rep.verified else 1

    if args.verify:
        rep = verify_wakeword_assets(config=cfg, project_root=root, deep_hash_verify=True)
        print(json.dumps(rep.to_dict(), indent=2) if args.json else f"Wake assets verified={rep.verified} | issues={rep.issues}")
        return 0 if rep.verified else 1

    plan = plan_wakeword_preparation(config=cfg, project_root=root)
    if args.json:
        print(json.dumps(plan.to_dict(), indent=2))
    else:
        print(f"Wake Plan ({plan.provider} / {plan.target_phrase}): {plan.non_commercial_notice}")
        print(f"  Code License: {plan.code_license} | Model License: {plan.pretrained_model_license}")
        print(f"  Deps Installed: {plan.dependencies_installed} | Missing Assets: {list(plan.missing_files)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
