"""Read-only search provider, query validation, and URL encoding inspector (Part 3.2)."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.tools.browser_control.search.errors import SearchError
from jarvis_lite.tools.browser_control.search.providers import SearchProviderRegistry
from jarvis_lite.tools.browser_control.search.query_validation import validate_search_query
from jarvis_lite.tools.browser_control.search.url_builder import (
    build_search_url,
    verify_encoded_roundtrip,
)


def inspect_search_state(
    *,
    provider: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    root = resolve_project_root()
    mgr = ConfigurationManager(project_root=root)
    cfg = mgr.load().config
    sc = cfg.search
    reg = SearchProviderRegistry(
        default_provider_id=sc.default_provider,
        enabled_overrides={
            "google": bool(sc.google_enabled),
            "youtube": bool(sc.youtube_enabled),
        },
    )

    data: dict[str, Any] = {
        "search_enabled": bool(cfg.automation.enabled and cfg.automation.browser_enabled and cfg.browser.enabled and sc.enabled),
        "default_provider": reg.get_default_provider().provider_id,
        "default_browser_mode": sc.default_browser_mode,
        "max_query_length": sc.max_query_length,
        "max_query_bytes": sc.max_query_bytes,
        "providers": [p.to_dict() for p in reg.list_providers()],
        "capabilities": {
            "managed_search": True,
            "default_browser_search": bool(sc.allow_default_browser_mode),
            "unicode_query_preservation": True,
            "destination_and_query_readback": True,
            "dom_result_selection": False,
            "video_playback": False,
        },
        "note": "Read-only inspection; no browser launched and no internet request sent.",
    }

    if query is not None:
        prov_id = provider or reg.get_default_provider().provider_id
        try:
            pdef = reg.resolve_provider_alias(prov_id)
            vq = validate_search_query(
                query,
                max_length=int(sc.max_query_length),
                max_utf8_bytes=int(sc.max_query_bytes),
            )
            url = build_search_url(pdef, vq.raw_query)
            roundtrip_ok, decoded = verify_encoded_roundtrip(
                url, pdef.query_parameter_name, vq.raw_query
            )
            data["query_check"] = {
                "valid": True,
                "provider_id": pdef.provider_id,
                "char_length": vq.char_length,
                "utf8_bytes": vq.utf8_bytes,
                "generated_url": url,
                "roundtrip_verified": roundtrip_ok,
                "decoded_query": decoded,
                "error_code": None,
            }
        except SearchError as exc:
            data["query_check"] = {
                "valid": False,
                "provider_id": prov_id,
                "error_code": exc.error_code,
                "message": str(exc),
            }

    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.inspect_search",
        description="Read-only inspection of JARVIS Lite search providers, query validation, and URL construction.",
    )
    parser.add_argument("--providers", action="store_true", help="Show registered providers.")
    parser.add_argument("--capabilities", action="store_true", help="Show Part 3.2 capability matrix.")
    parser.add_argument("--provider", default=None, help="Target search provider ('google' or 'youtube').")
    parser.add_argument("--query", default=None, help="Literal search query to validate and encode locally.")
    parser.add_argument("--json", action="store_true", help="Output JSON only.")
    args = parser.parse_args(argv)

    data = inspect_search_state(provider=args.provider, query=args.query)
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0 if data.get("query_check", {}).get("valid", True) else 1

    print("==============================================")
    print("   JARVIS LITE - SEARCH INSPECTION (PART 3.2)")
    print("==============================================")
    print(f"Search Enabled   : {data['search_enabled']}")
    print(f"Default Provider : {data['default_provider']} (mode={data['default_browser_mode']})")
    print(f"Limits           : max_chars={data['max_query_length']}, max_bytes={data['max_query_bytes']}")
    print("Providers        :")
    for p in data["providers"]:
        print(
            f"  - {p['display_name']} [{p['provider_id']}]: "
            f"{p['scheme']}://{p['canonical_host']}{p['search_path']}?{p['query_parameter_name']}=<q> "
            f"(enabled={p['enabled']})"
        )
    if "query_check" in data:
        qc = data["query_check"]
        print("Query Check      :")
        if qc["valid"]:
            print(f"  Valid      : True ({qc['char_length']} chars, {qc['utf8_bytes']} bytes)")
            print(f"  URL        : {qc['generated_url']}")
            print(f"  Round-trip : {qc['roundtrip_verified']}")
        else:
            print(f"  Valid      : False ({qc['error_code']}): {qc['message']}")
    if args.capabilities:
        print(f"Capabilities     : {data['capabilities']}")
    print("==============================================")
    return 0 if data.get("query_check", {}).get("valid", True) else 1


if __name__ == "__main__":
    sys.exit(main())
