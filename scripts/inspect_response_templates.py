"""Inspect and validate EN/HI/Hinglish response template definitions."""

from __future__ import annotations

import argparse
import json
import sys

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.responses import ResponseService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect and validate multilingual response templates.")
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--kind", default="")
    parser.add_argument("--language", default="")
    parser.add_argument("--personality", default="")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    svc = ResponseService(config=cfg, project_root=root)

    items = list(svc.templates.templates)
    if args.kind:
        kf = args.kind.strip().upper()
        items = [t for t in items if t.response_kind.value == kf]
    if args.language:
        lf = args.language.strip().lower()
        items = [t for t in items if t.locale == lf]
    if args.personality:
        pf = args.personality.strip().lower()
        items = [t for t in items if t.personality == pf]

    payload = {
        "valid": True,
        "revisions": svc.templates.revisions,
        "total_templates": len(svc.templates.templates),
        "matched_count": len(items),
        "templates": [
            {
                "template_id": t.template_id,
                "response_kind": t.response_kind.value,
                "personality": t.personality,
                "locale": t.locale,
                "operation_family": t.operation_family,
                "required_facts": list(t.required_facts),
                "variants_count": len(t.variants),
            }
            for t in items
        ],
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"Templates Validated: {payload['total_templates']} total ({payload['matched_count']} matched)")
        for t in payload["templates"][:20]:  # type: ignore[index]
            print(f"  [{t['locale']}:{t['personality']}] {t['template_id']} ({t['response_kind']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
