"""Optional isolated project-local Python worker for interruptible Kokoro ONNX synthesis."""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.voice.synthesis.kokoro_provider import KokoroOnnxProvider
from jarvis_lite.voice.synthesis.models import SpeechRequest


def _main() -> int:
    raw = sys.stdin.read()
    if not raw.strip():
        sys.stdout.write(json.dumps({"ok": False, "error_code": "TTS_SYNTHESIS_FAILED", "message": "Empty IPC request."}))
        return 2

    req_data = json.loads(raw)
    root = Path(str(req_data["project_root"])).resolve()
    cfg = ConfigurationManager(project_root=root).load().config
    budget = ResourceBudgetManager(cfg.performance, target_dir=root)
    prov = KokoroOnnxProvider(config=cfg, project_root=root, budget_manager=budget)
    sreq = SpeechRequest(
        request_id=str(req_data.get("request_id", "worker_req")),
        text=str(req_data["text"]),
        requested_language=str(req_data.get("language", "en")),
        voice_id=str(req_data.get("voice_id", "")),
        preset_id=str(req_data.get("preset_id", "")),
        speed=float(req_data.get("speed", 1.0)),
    )
    res = prov.synthesize(sreq)
    payload = res.to_safe_dict()
    payload["ok"] = res.waveform is not None
    if res.waveform is not None:
        payload["pcm16_b64"] = base64.b64encode(res.waveform.pcm16_bytes).decode("ascii")
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    prov.unload()
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(_main())
